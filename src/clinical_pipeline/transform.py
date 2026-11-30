import json
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd

from clinical_pipeline import anonymize
from clinical_pipeline.config import BRONZE_DIR, SILVER_DIR, TABLES, ensure_directories
from clinical_pipeline.quality import write_quality_report, write_quarantine_records

REQUIRED = {
    "patients": {
        "patient_id",
        "trial_id",
        "site_id",
        "enrollment_date",
        "age",
        "sex",
        "enrollment_status",
        "source_updated_at",
    },
    "trials": {"trial_id", "trial_name", "therapeutic_area", "phase", "source_updated_at"},
    "visits": {
        "visit_id",
        "patient_id",
        "trial_id",
        "visit_date",
        "visit_status",
        "source_updated_at",
    },
    "lab_results": {
        "lab_result_id",
        "patient_id",
        "trial_id",
        "visit_id",
        "analyte",
        "result_value",
        "source_updated_at",
    },
}
PRIMARY_KEYS = {
    "patients": "patient_id",
    "trials": "trial_id",
    "visits": "visit_id",
    "lab_results": "lab_result_id",
}


def keep_latest_record(frame: pd.DataFrame, key: str) -> pd.DataFrame:
    """Keep the newest source version for each business key."""
    return (
        frame.sort_values("source_updated_at", kind="stable")
        .drop_duplicates(subset=[key], keep="last")
        .reset_index(drop=True)
        .copy()
    )


def _quarantine_rows(
    frame: pd.DataFrame,
    reasons: pd.Series,
    *,
    table: str,
    batch_id: str,
) -> list[dict[str, object]]:
    rejected = []
    timestamp = datetime.now(UTC).isoformat()
    for index in frame.index[reasons.fillna("").ne("")]:
        row = frame.loc[index]
        key = row.get(PRIMARY_KEYS[table])
        rejected.append(
            {
                "batch_id": batch_id,
                "table_name": table,
                "business_key": None if pd.isna(key) else str(key),
                "rejection_reason": reasons.loc[index],
                "source_file": row.get("source_file"),
                "quarantined_at": timestamp,
                "row_data_json": json.dumps(row.to_dict(), default=str),
            }
        )
    return rejected


def _mark(reasons: pd.Series, mask: pd.Series, message: str) -> None:
    mask = mask.fillna(True)
    current = reasons.loc[mask].fillna("")
    reasons.loc[mask] = current.map(lambda value: f"{value}; {message}" if value else message)


def _validate_timestamp(frame: pd.DataFrame, table: str, batch_id: str):
    parsed = pd.to_datetime(frame["source_updated_at"], errors="coerce", utc=True)
    reasons = pd.Series("", index=frame.index, dtype="string")
    _mark(reasons, parsed.isna(), "missing_or_invalid_source_updated_at")
    rejected = _quarantine_rows(frame, reasons, table=table, batch_id=batch_id)
    accepted = frame.loc[reasons.eq("")].copy()
    accepted["source_updated_at"] = parsed.loc[accepted.index]
    return accepted, rejected


def _validate_domain_rows(
    frame: pd.DataFrame,
    table: str,
    batch_id: str,
    checks: list[tuple[pd.Series, str]],
):
    reasons = pd.Series("", index=frame.index, dtype="string")
    for mask, message in checks:
        _mark(reasons, mask, message)
    rejected = _quarantine_rows(frame, reasons, table=table, batch_id=batch_id)
    return frame.loc[reasons.eq("")].copy(), rejected


def transform_to_silver(
    bronze_dir: Path = BRONZE_DIR,
    silver_dir: Path = SILVER_DIR,
) -> dict[str, int]:
    """Validate Bronze data, quarantine bad records, anonymize, and publish Silver."""
    ensure_directories()
    bronze_dir, silver_dir = Path(bronze_dir), Path(silver_dir)
    report_path = silver_dir.parent / "quality" / "quality_report.json"

    runs = sorted(
        run for run in bronze_dir.glob("run_id=*") if run.is_dir() and (run / "_SUCCESS").is_file()
    )
    if not runs:
        raise FileNotFoundError("No completed Bronze batch found; run ingestion first.")
    latest_run = runs[-1]
    batch_id = latest_run.name.removeprefix("run_id=")

    frames: dict[str, pd.DataFrame] = {}
    source_counts: dict[str, int] = {}
    quarantine: list[dict[str, object]] = []

    # Structural failures remain batch-fatal: do not silently process partial schemas.
    for table in TABLES:
        path = latest_run / f"{table}.parquet"
        if not path.is_file():
            raise FileNotFoundError(f"Completed Bronze batch is missing {table}.parquet")
        frame = pd.read_parquet(path).reset_index(drop=True)
        missing = REQUIRED[table] - set(frame.columns)
        if missing:
            raise ValueError(f"{table} missing required columns: {sorted(missing)}")
        source_counts[table] = len(frame)
        frame, rejected = _validate_timestamp(frame, table, batch_id)
        quarantine.extend(rejected)
        frames[table] = frame

    # Normalize and validate trial records first; downstream records must reference valid trials.
    trials = frames["trials"]
    trials, rejected = _validate_domain_rows(
        trials,
        "trials",
        batch_id,
        [
            (
                trials["trial_id"].isna() | trials["trial_id"].astype("string").str.strip().eq(""),
                "missing_trial_id",
            )
        ],
    )
    quarantine.extend(rejected)
    trials = keep_latest_record(trials, "trial_id")
    valid_trials = set(trials["trial_id"].dropna())

    patients = frames["patients"]
    patients["enrollment_date"] = pd.to_datetime(patients["enrollment_date"], errors="coerce")
    patients["age"] = pd.to_numeric(patients["age"], errors="coerce")
    patients["enrollment_status"] = (
        patients["enrollment_status"].astype("string").str.strip().str.title()
    )
    patient_checks = [
        (
            patients["patient_id"].isna()
            | patients["patient_id"].astype("string").str.strip().eq(""),
            "missing_patient_id",
        ),
        (
            patients["trial_id"].isna() | ~patients["trial_id"].isin(valid_trials),
            "unknown_or_missing_trial_id",
        ),
        (patients["enrollment_date"].isna(), "invalid_enrollment_date"),
        (patients["age"].isna() | ~patients["age"].between(18, 100), "age_outside_18_to_100"),
        (
            ~patients["enrollment_status"].isin(
                {"Screening", "Enrolled", "Withdrawn", "Completed"}
            ),
            "invalid_enrollment_status",
        ),
    ]
    patients, rejected = _validate_domain_rows(patients, "patients", batch_id, patient_checks)
    quarantine.extend(rejected)
    patients["age"] = patients["age"].astype("Int64")
    patients = keep_latest_record(patients, "patient_id")
    valid_patients = set(patients["patient_id"].dropna())

    visits = frames["visits"]
    visits["visit_date"] = pd.to_datetime(visits["visit_date"], errors="coerce")
    visits["visit_status"] = visits["visit_status"].astype("string").str.strip().str.title()
    visit_checks = [
        (
            visits["visit_id"].isna() | visits["visit_id"].astype("string").str.strip().eq(""),
            "missing_visit_id",
        ),
        (
            visits["patient_id"].isna() | ~visits["patient_id"].isin(valid_patients),
            "unknown_or_missing_patient_id",
        ),
        (
            visits["trial_id"].isna() | ~visits["trial_id"].isin(valid_trials),
            "unknown_or_missing_trial_id",
        ),
        (visits["visit_date"].isna(), "invalid_visit_date"),
        (
            ~visits["visit_status"].isin({"Completed", "Scheduled", "Missed", "Cancelled"}),
            "invalid_visit_status",
        ),
    ]
    visits, rejected = _validate_domain_rows(visits, "visits", batch_id, visit_checks)
    quarantine.extend(rejected)
    visits = keep_latest_record(visits, "visit_id")
    valid_visits = set(visits["visit_id"].dropna())

    labs = frames["lab_results"]
    labs["collection_date"] = pd.to_datetime(labs["collection_date"], errors="coerce")
    labs["result_value"] = pd.to_numeric(labs["result_value"], errors="coerce")
    labs["analyte"] = labs["analyte"].astype("string").str.strip()
    lab_checks = [
        (
            labs["lab_result_id"].isna()
            | labs["lab_result_id"].astype("string").str.strip().eq(""),
            "missing_lab_result_id",
        ),
        (
            labs["patient_id"].isna() | ~labs["patient_id"].isin(valid_patients),
            "unknown_or_missing_patient_id",
        ),
        (
            labs["trial_id"].isna() | ~labs["trial_id"].isin(valid_trials),
            "unknown_or_missing_trial_id",
        ),
        (
            labs["visit_id"].isna() | ~labs["visit_id"].isin(valid_visits),
            "unknown_or_missing_visit_id",
        ),
        (labs["collection_date"].isna(), "invalid_collection_date"),
        (labs["result_value"].isna(), "missing_or_non_numeric_result_value"),
        (labs["analyte"].isna() | labs["analyte"].eq(""), "missing_analyte"),
    ]
    labs, rejected = _validate_domain_rows(labs, "lab_results", batch_id, lab_checks)
    quarantine.extend(rejected)
    labs = keep_latest_record(labs, "lab_result_id")

    # Hash participant identifiers consistently across related tables and shift dates.
    patients = anonymize.shift_dates(patients, ["enrollment_date"], "patient_id")
    visits = anonymize.shift_dates(visits, ["visit_date"], "patient_id")
    labs = anonymize.shift_dates(labs, ["collection_date"], "patient_id")
    patients["patient_id"] = patients["patient_id"].map(anonymize.deterministic_hash)
    visits["patient_id"] = visits["patient_id"].map(anonymize.deterministic_hash)
    labs["patient_id"] = labs["patient_id"].map(anonymize.deterministic_hash)

    output = {"patients": patients, "trials": trials, "visits": visits, "lab_results": labs}
    silver_dir.mkdir(parents=True, exist_ok=True)
    counts: dict[str, int] = {}
    metrics: dict[str, dict[str, int]] = {}
    for table, frame in output.items():
        counts[table] = len(frame)
        metrics[table] = {
            "source_rows": source_counts[table],
            "silver_rows": len(frame),
            "deduplicated_rows": max(
                0,
                source_counts[table]
                - len(frame)
                - sum(1 for r in quarantine if r["table_name"] == table),
            ),
            "quarantined_rows": sum(1 for r in quarantine if r["table_name"] == table),
        }
        destination = silver_dir / f"{table}.parquet"
        temporary = silver_dir / f".{table}.tmp.parquet"
        frame.to_parquet(temporary, index=False)
        temporary.replace(destination)

    quarantine_file = (
        silver_dir.parent / "quarantine" / f"run_id={batch_id}" / "rejected_records.parquet"
    )
    write_quarantine_records(quarantine, quarantine_file)
    write_quality_report(
        metrics,
        report_path,
        rejected_rows=len(quarantine),
        quarantine_file=str(quarantine_file),
        batch_id=batch_id,
    )
    return counts

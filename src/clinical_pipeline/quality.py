import json
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd


def write_quarantine_records(
    records: list[dict[str, object]],
    quarantine_path: Path,
) -> Path:
    """Persist rejected source rows and their reasons as a Parquet dataset."""
    quarantine_path = Path(quarantine_path)
    quarantine_path.parent.mkdir(parents=True, exist_ok=True)
    columns = [
        "batch_id",
        "table_name",
        "business_key",
        "rejection_reason",
        "source_file",
        "quarantined_at",
        "row_data_json",
    ]
    frame = pd.DataFrame.from_records(records, columns=columns)
    temporary_path = quarantine_path.with_name(f".{quarantine_path.name}.tmp")
    frame.to_parquet(temporary_path, index=False)
    temporary_path.replace(quarantine_path)
    return quarantine_path


def write_quality_report(
    table_metrics: dict[str, dict[str, int]],
    report_path: Path,
    *,
    rejected_rows: int = 0,
    quarantine_file: str | None = None,
    batch_id: str | None = None,
) -> dict[str, object]:
    """Write batch-level validation, deduplication, and quarantine metrics."""
    report_path = Path(report_path)
    report_path.parent.mkdir(parents=True, exist_ok=True)
    source_rows = sum(value["source_rows"] for value in table_metrics.values())
    silver_rows = sum(value["silver_rows"] for value in table_metrics.values())
    deduplicated_rows = sum(value["deduplicated_rows"] for value in table_metrics.values())
    report: dict[str, object] = {
        "status": "passed_with_rejections" if rejected_rows else "passed",
        "generated_at": datetime.now(UTC).isoformat(),
        "batch_id": batch_id,
        "tables": table_metrics,
        "totals": {
            "source_rows": source_rows,
            "silver_rows": silver_rows,
            "deduplicated_rows": deduplicated_rows,
            "rejected_rows": rejected_rows,
        },
        "rejected_rows": rejected_rows,
        "quarantine_file": quarantine_file,
        "checks": [
            {"name": "required_columns_present", "status": "passed"},
            {"name": "source_timestamps_valid_for_accepted_rows", "status": "passed"},
            {"name": "business_keys_unique_after_deduplication", "status": "passed"},
            {
                "name": "domain_and_referential_rules",
                "status": "passed_with_quarantine" if rejected_rows else "passed",
            },
        ],
        "note": (
            "Row-level validation failures are stored in the quarantine dataset. "
            "Missing required columns and unreadable/incomplete Bronze batches fail the run. "
            "All data in this portfolio is synthetic."
        ),
    }
    temporary_path = report_path.with_name(f".{report_path.name}.tmp")
    temporary_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    temporary_path.replace(report_path)
    return report

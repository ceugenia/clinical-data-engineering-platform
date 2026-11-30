import json
import os
import shutil
import subprocess
import time
import uuid
from datetime import UTC, datetime

from clinical_pipeline.config import (
    DB_PATH,
    DBT_DIR,
    SILVER_DIR,
    WAREHOUSE_DIR,
    ensure_directories,
)
from clinical_pipeline.generate import generate_data
from clinical_pipeline.incremental import apply_incremental_upserts
from clinical_pipeline.ingest import ingest_sources
from clinical_pipeline.transform import transform_to_silver


def _write_audit_log(record: dict[str, object]) -> None:
    log_path = WAREHOUSE_DIR / "pipeline_runs.jsonl"
    with log_path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(record, default=str) + "\n")


def _run_dbt(command: str, dbt_executable: str, env: dict[str, str]) -> None:
    """Run a dbt command with the same project/profile/vars configuration."""
    subprocess.run(
        [
            dbt_executable,
            command,
            "--project-dir",
            str(DBT_DIR),
            "--profiles-dir",
            str(DBT_DIR),
            "--vars",
            json.dumps({"silver_dir": str(SILVER_DIR).replace("\\", "/")}),
        ],
        check=True,
        cwd=DBT_DIR.parent,
        env=env,
    )


def run_pipeline(
    generate: bool = True,
    run_dbt: bool = True,
    seed: int = 42,
) -> dict[str, object]:
    """Run generation, ingestion, validation, upserts, dbt snapshots, and models."""
    ensure_directories()
    run_id = str(uuid.uuid4())
    started_at = datetime.now(UTC)
    start_timer = time.perf_counter()
    bronze: dict[str, int] = {}
    silver: dict[str, int] = {}
    incremental: dict[str, object] = {"status": "skipped"}
    dbt_status = "skipped"
    status = "failed"
    error = None
    current_stage = "initialization"

    try:
        if generate:
            current_stage = "generation"
            generate_data(seed=seed)

        current_stage = "ingestion"
        bronze = ingest_sources()

        current_stage = "transformation"
        silver = transform_to_silver()

        current_stage = "incremental"
        incremental = apply_incremental_upserts()

        if run_dbt:
            dbt_executable = shutil.which("dbt")
            if dbt_executable is None:
                raise RuntimeError(
                    "dbt executable not found. Install dbt-duckdb in the active environment."
                )
            env = os.environ.copy()
            env["CLINICAL_DUCKDB_PATH"] = str(DB_PATH)

            # Snapshot first so dbt can preserve patient attribute history before rebuilding marts.
            current_stage = "dbt_snapshot"
            _run_dbt("snapshot", dbt_executable, env)

            current_stage = "dbt_build"
            _run_dbt("build", dbt_executable, env)
            dbt_status = "passed"

        status = "success"
        current_stage = "completed"

    except Exception as exc:
        error = {"type": type(exc).__name__, "message": str(exc)}
        if current_stage == "incremental":
            incremental = {"status": "failed"}
        raise

    finally:
        finished_at = datetime.now(UTC)
        audit_record = {
            "run_id": run_id,
            "status": status,
            "started_at": started_at.isoformat(),
            "finished_at": finished_at.isoformat(),
            "duration_seconds": round(time.perf_counter() - start_timer, 3),
            "bronze_row_counts": bronze,
            "silver_row_counts": silver,
            "incremental": incremental,
            "dbt": dbt_status,
            "warehouse": str(DB_PATH),
            "failed_stage": current_stage if status == "failed" else None,
            "error": error,
        }
        _write_audit_log(audit_record)

    return audit_record

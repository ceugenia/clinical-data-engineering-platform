from __future__ import annotations

from pathlib import Path

import duckdb
import pandas as pd

MODEL_TABLES = (
    "mart_trial_operations",
    "dim_patient",
    "fct_visit",
    "fct_lab_result",
    "mart_lab_analyte",
    "mart_site_performance",
)
SNAPSHOT_CANDIDATES = (
    ("snapshots", "patient_history_snapshot"),
    ("main", "patient_history_snapshot"),
    ("main", "patient_history_snapshot"),
)


def _quote_identifier(value: str) -> str:
    """Quote an identifier discovered from DuckDB metadata."""
    return '"' + value.replace('"', '""') + '"'


def load_dashboard_data(db_path: Path) -> dict[str, pd.DataFrame]:
    """Load dbt models and an optional patient snapshot from DuckDB, read-only."""
    db_path = Path(db_path)
    if not db_path.is_file():
        raise FileNotFoundError(f"DuckDB warehouse not found: {db_path}")

    connection = duckdb.connect(str(db_path), read_only=True)
    try:
        available = {
            (str(row[0]), str(row[1]))
            for row in connection.execute(
                """
                SELECT table_schema, table_name
                FROM information_schema.tables
                WHERE table_type IN ('BASE TABLE', 'VIEW')
                """
            ).fetchall()
        }
        main_available = {name for schema, name in available if schema == "main"}
        missing = sorted(set(MODEL_TABLES) - main_available)
        if missing:
            raise RuntimeError(
                "Missing dbt models: "
                + ", ".join(missing)
                + ". Run `python -m clinical_pipeline run` first."
            )

        result: dict[str, pd.DataFrame] = {}
        for table in MODEL_TABLES:
            result[table] = connection.execute(
                f"SELECT * FROM main.{_quote_identifier(table)}"
            ).fetchdf()

        snapshot_location = next(
            ((schema, table) for schema, table in SNAPSHOT_CANDIDATES if (schema, table) in available),
            None,
        )
        if snapshot_location is None:
            # Search any schema for a snapshot with the expected table name.
            snapshot_location = next(
                ((schema, table) for schema, table in sorted(available) if table == "patient_history_snapshot"),
                None,
            )

        if snapshot_location:
            schema, table = snapshot_location
            result["patient_history_snapshot"] = connection.execute(
                f"SELECT * FROM {_quote_identifier(schema)}.{_quote_identifier(table)}"
            ).fetchdf()
        else:
            result["patient_history_snapshot"] = pd.DataFrame()

        return result
    finally:
        connection.close()

import json

import pandas as pd
import pytest

from clinical_pipeline.ingest import ingest_sources
from clinical_pipeline.transform import transform_to_silver


def test_silver_deduplicates(source_dir, tmp_path):
    bronze, silver = tmp_path / "bronze", tmp_path / "silver"
    ingest_sources(source_dir, bronze)
    counts = transform_to_silver(bronze, silver)
    assert counts["patients"] == 240
    assert counts["visits"] == 1200
    assert pd.read_parquet(silver / "patients.parquet").patient_id.is_unique
    assert pd.read_parquet(silver / "visits.parquet").visit_id.is_unique
    report = tmp_path / "quality" / "quality_report.json"
    assert report.exists()
    assert json.loads(report.read_text(encoding="utf-8"))["rejected_rows"] == 0


def test_transform_ignores_incomplete_bronze_batch(source_dir, tmp_path):
    bronze = tmp_path / "bronze"
    ingest_sources(source_dir, bronze)
    incomplete = bronze / "run_id=99999999T999999999999Z"
    incomplete.mkdir()
    (incomplete / "patients.parquet").write_bytes(b"not a parquet file")
    counts = transform_to_silver(bronze, tmp_path / "silver")
    assert counts["patients"] == 240


def test_invalid_age_is_quarantined_and_dependents_are_rejected(source_dir, tmp_path):
    patients = pd.read_csv(source_dir / "patients.csv")
    patients.loc[0, "age"] = 5
    patients.to_csv(source_dir / "patients.csv", index=False)

    bronze, silver = tmp_path / "bronze", tmp_path / "silver"
    ingest_sources(source_dir, bronze)
    counts = transform_to_silver(bronze, silver)

    assert counts["patients"] == 239
    assert counts["visits"] == 1195
    quarantine_path = tmp_path / "quarantine"
    files = list(quarantine_path.glob("run_id=*/rejected_records.parquet"))
    assert len(files) == 1
    rejected = pd.read_parquet(files[0])
    assert "age_outside_18_to_100" in set(rejected["rejection_reason"])
    assert "unknown_or_missing_patient_id" in set(rejected["rejection_reason"])

    report = json.loads((tmp_path / "quality" / "quality_report.json").read_text())
    assert report["rejected_rows"] > 0
    assert report["status"] == "passed_with_rejections"


def test_missing_required_column_fails_batch(source_dir, tmp_path):
    patients = pd.read_csv(source_dir / "patients.csv").drop(columns=["patient_id"])
    patients.to_csv(source_dir / "patients.csv", index=False)
    bronze = tmp_path / "bronze"
    ingest_sources(source_dir, bronze)
    with pytest.raises(ValueError, match="missing required columns"):
        transform_to_silver(bronze, tmp_path / "silver")

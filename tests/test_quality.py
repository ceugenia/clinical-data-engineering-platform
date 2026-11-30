import pandas as pd

from clinical_pipeline.quality import write_quality_report, write_quarantine_records


def test_quarantine_records_are_written_as_parquet(tmp_path):
    path = tmp_path / "quarantine" / "rejected_records.parquet"
    records = [
        {
            "batch_id": "batch-1",
            "table_name": "patients",
            "business_key": "synthetic-patient-1",
            "rejection_reason": "age_outside_18_to_100",
            "source_file": "patients.csv",
            "quarantined_at": "2026-01-01T00:00:00+00:00",
            "row_data_json": '{"age": 5}',
        }
    ]
    result = write_quarantine_records(records, path)
    assert result.exists()
    frame = pd.read_parquet(result)
    assert len(frame) == 1
    assert frame.loc[0, "rejection_reason"] == "age_outside_18_to_100"


def test_quality_report_counts_rejected_rows(tmp_path):
    report_path = tmp_path / "quality" / "quality_report.json"
    report = write_quality_report(
        {
            "patients": {
                "source_rows": 10,
                "silver_rows": 9,
                "deduplicated_rows": 0,
                "quarantined_rows": 1,
            }
        },
        report_path,
        rejected_rows=1,
        quarantine_file="quarantine/rejected_records.parquet",
        batch_id="batch-1",
    )
    assert report_path.exists()
    assert report["status"] == "passed_with_rejections"
    assert report["totals"]["rejected_rows"] == 1

import duckdb

con = duckdb.connect(
    "data/warehouse/clinical.duckdb",
    read_only=True
)

print("=== PATIENT HISTORY SNAPSHOT ===")
print(con.execute("""
    SELECT
        patient_id,
        enrollment_status,
        source_updated_at,
        dbt_valid_from,
        dbt_valid_to,
        CASE
            WHEN dbt_valid_to IS NULL THEN 'CURRENT'
            ELSE 'HISTORICAL'
        END AS version_status
    FROM snapshots.patient_history_snapshot
    WHERE patient_id = '21a0d8e723ea9c9c'
    ORDER BY dbt_valid_from
""").fetchdf().to_string(index=False))

print("\n=== SNAPSHOT SUMMARY ===")
print(con.execute("""
    SELECT
        COUNT(*) AS total_versions,
        COUNT(DISTINCT patient_id) AS unique_patients,
        SUM(CASE WHEN dbt_valid_to IS NULL THEN 1 ELSE 0 END)
            AS current_versions
    FROM snapshots.patient_history_snapshot
""").fetchdf().to_string(index=False))

con.close()

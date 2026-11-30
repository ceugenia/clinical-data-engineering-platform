import duckdb

db_path = "data/warehouse/clinical.duckdb"
con = duckdb.connect(db_path, read_only=True)

tables = con.execute("""
    SELECT table_schema, table_name, table_type
    FROM information_schema.tables
    WHERE table_schema = 'snapshots'
    ORDER BY table_name
""").fetchdf()

print("=== SNAPSHOT OBJECTS ===")
print(tables.to_string(index=False))

if (
    not tables.empty
    and "patient_history_snapshot" in tables["table_name"].values
):
    print("\n=== LEGACY AND ANONYMIZED PATIENT RECORDS ===")
    result = con.execute("""
        SELECT
            patient_id,
            enrollment_status,
            source_updated_at,
            dbt_valid_from,
            dbt_valid_to
        FROM snapshots.patient_history_snapshot
        WHERE patient_id IN (
            'PT-00001',
            '21a0d8e723ea9c9c'
        )
        ORDER BY patient_id, dbt_valid_from
    """).fetchdf()

    print(result.to_string(index=False))
else:
    print("\nSnapshot table not found. Do not drop anything.")

con.close()

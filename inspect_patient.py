import duckdb

con = duckdb.connect("data/warehouse/clinical.duckdb", read_only=True)

print("PATIENT HISTORY:")
print(con.execute("""
    SELECT patient_id, enrollment_status, valid_from, valid_to, is_current
    FROM main.dim_patient_history
    WHERE patient_id = ?
    ORDER BY valid_from
""", ["PT-00001"]).fetchdf().to_string(index=False))

print("\nSNAPSHOT SOURCE:")
print(con.execute("""
    SELECT patient_id, enrollment_status, source_updated_at
    FROM read_parquet('data/silver/patients.parquet')
    WHERE patient_id = ?
""", ["PT-00001"]).fetchdf().to_string(index=False))

con.close()

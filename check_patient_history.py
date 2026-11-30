import duckdb

connection = duckdb.connect(
    "data/warehouse/clinical.duckdb",
    read_only=True,
)

query = """
SELECT
    patient_id,
    enrollment_status,
    valid_from,
    valid_to,
    is_current
FROM main.dim_patient_history
WHERE patient_id = ?
ORDER BY valid_from
"""

result = connection.execute(query, ["PT-00001"]).fetchdf()
print(result.to_string(index=False))

connection.close()

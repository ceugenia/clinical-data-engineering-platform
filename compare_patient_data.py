import duckdb
import pandas as pd

print("SOURCE CSV:")
source = pd.read_csv("data/source/patients.csv")
print(
    source.loc[source["patient_id"] == "PT-00001",
               ["patient_id", "enrollment_status", "source_updated_at"]]
    .to_string(index=False)
)

print("\nSILVER PARQUET:")
con = duckdb.connect("data/warehouse/clinical.duckdb", read_only=True)
silver = con.execute("""
    SELECT patient_id, enrollment_status, source_updated_at
    FROM read_parquet('data/silver/patients.parquet')
    WHERE patient_id = ?
""", ["PT-00001"]).fetchdf()
print(silver.to_string(index=False))
con.close()

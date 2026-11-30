from pathlib import Path
import pandas as pd

from clinical_pipeline import anonymize
from clinical_pipeline.config import SOURCE_DIR, BRONZE_DIR, SILVER_DIR

patient_id = "PT-00001"

print("=== SOURCE ===")
source = pd.read_csv(SOURCE_DIR / "patients.csv")
print(source.loc[source["patient_id"] == patient_id,
                 ["patient_id", "enrollment_status", "source_updated_at"]]
      .to_string(index=False))

print("\n=== LATEST BRONZE BATCH ===")
runs = sorted(
    run for run in BRONZE_DIR.glob("run_id=*")
    if run.is_dir() and (run / "_SUCCESS").is_file()
)

if not runs:
    raise RuntimeError("No completed Bronze batches found.")

latest = runs[-1]
print("Batch:", latest.name)

bronze = pd.read_parquet(latest / "patients.parquet")
print(bronze.loc[bronze["patient_id"] == patient_id,
                 ["patient_id", "enrollment_status", "source_updated_at"]]
      .to_string(index=False))

print("\n=== ANONYMIZED ID ===")
hashed_id = anonymize.deterministic_hash(patient_id)
print("Original:", patient_id)
print("Hashed:", hashed_id)

print("\n=== SILVER ===")
silver = pd.read_parquet(SILVER_DIR / "patients.parquet")
print(silver.loc[silver["patient_id"].astype(str) == str(hashed_id)]
      .to_string(index=False))

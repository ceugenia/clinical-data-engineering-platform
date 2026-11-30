import duckdb

db_path = "data/warehouse/clinical.duckdb"
con = duckdb.connect(db_path)

objects = con.execute("""
    SELECT table_type
    FROM information_schema.tables
    WHERE table_schema = 'snapshots'
      AND table_name = 'patient_history_snapshot'
""").fetchall()

if not objects:
    raise RuntimeError("Snapshot table not found. Nothing was removed.")

if objects[0][0] != "BASE TABLE":
    raise RuntimeError(
        f"Expected BASE TABLE, found {objects[0][0]}. Nothing was removed."
    )

con.execute("DROP TABLE snapshots.patient_history_snapshot")

remaining = con.execute("""
    SELECT COUNT(*)
    FROM information_schema.tables
    WHERE table_schema = 'snapshots'
      AND table_name = 'patient_history_snapshot'
""").fetchone()[0]

if remaining != 0:
    raise RuntimeError("Snapshot table still exists.")

print("SUCCESS: Only snapshots.patient_history_snapshot was removed.")

con.close()

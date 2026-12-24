from pathlib import Path
import duckdb
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
con = duckdb.connect()

tables = {
    "orders_unit_economics": (ROOT / "data/processed/orders_unit_economics.csv", False),
    "store_night_calendar": (ROOT / "data/processed/store_night_calendar.csv", False),
    "stores": (ROOT / "data/raw/stores.csv", False),
    "experiment_assignment": (ROOT / "data/raw/experiment_assignment.csv", False),
    "orders_raw": (ROOT / "data/raw/orders.csv", True),
}

for name, (path, all_varchar) in tables.items():
    p = path.resolve().as_posix()
    opts = ", all_varchar=true" if all_varchar else ", sample_size=-1"
    con.execute(f"CREATE VIEW {name} AS SELECT * FROM read_csv_auto('{p}'{opts})")

sql_text = (ROOT / "sql/m3_queries.sql").read_text(encoding="utf-8")

for chunk in sql_text.split(";"):
    lines = [
        ln for ln in chunk.splitlines()
        if ln.strip() and not ln.strip().startswith("--")
    ]
    if not lines:
        continue
    headers = [ln.strip() for ln in chunk.splitlines() if ln.strip().startswith("-- Q")]
    print(f"\n=== {headers[0] if headers else 'Query'} ===")
    cur = con.execute(chunk)
    cols = [d[0] for d in cur.description]
    print(pd.DataFrame(cur.fetchall(), columns=cols).to_string(index=False))
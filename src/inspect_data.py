from pathlib import Path
import pandas as pd

DATA_DIR = Path("data/raw")
OUT_PATH = Path("docs/raw_audit.txt")
lines = []

def log(text=""):
    print(text)
    lines.append(str(text))

for path in sorted(DATA_DIR.glob("*.csv")):
    log(f"\n{'='*60}\nFILE: {path.name}\n{'='*60}")
    df = pd.read_csv(path)
    log(f"Shape: {df.shape}")
    log(f"Exact duplicate rows: {df.duplicated().sum()}")
    log("\nColumns & Dtypes:\n" + df.dtypes.to_string())
    nulls = df.isna().sum()
    nulls = nulls[nulls > 0]
    log("\nNull counts:\n" + (nulls.to_string() if not nulls.empty else "None"))
    log("\nSample rows:\n" + df.sample(n=3, random_state=42).to_string())

orders_path = DATA_DIR / "orders.csv"
if orders_path.exists():
    orders = pd.read_csv(orders_path)
    log(f"\n{'='*60}\nORDERS DEEP CHECK\n{'='*60}")
    for col in orders.columns:
        cl = col.lower()
        if cl =="city":
            log(f"\nUnique values in '{col}':\n{orders[col].value_counts(dropna=False).head(30).to_string()}")
        elif cl =="order_id":
            log(f"\nUnique '{col}': {orders[col].nunique()} out of {len(orders)} rows")
        elif cl =="created_at":
            log(f"\nSample '{col}': {orders[col].dropna().astype(str).sample(n=min(8, len(orders)), random_state=42).tolist()}")
    log("\nNumeric summary:\n" + orders.describe().to_string())

rider_cost = DATA_DIR / "cost_rider_by_hour.csv"
if rider_cost.exists():
    log(f"\n{'='*60}\nFULL cost_rider_by_hour.csv\n{'='*60}")
    log(pd.read_csv(rider_cost).to_string())

OUT_PATH.write_text("\n".join(lines), encoding="utf-8")
print(f"\nSaved audit report to {OUT_PATH}")
from pathlib import Path
import numpy as np
import pandas as pd


ROOT = Path(__file__).resolve().parent.parent
DELIVERED_PATH = ROOT / "data" / "processed" / "orders_delivered.csv"
REFUNDED_PATH = ROOT / "data" / "processed" / "orders_refunded.csv"
STORES_PATH = ROOT / "data" / "raw" / "stores.csv"
RIDER_COST_PATH = ROOT / "data" / "raw" / "cost_rider_by_hour.csv"

TAKE_RATE = 0.22
PACKAGING_COST = 7.0
NIGHT_STORE_FIXED_COST = 2300.0
LAUNCH_DATE = pd.Timestamp("2026-09-28")

delivered = pd.read_csv(DELIVERED_PATH)
refunded = pd.read_csv(REFUNDED_PATH)
stores = pd.read_csv(STORES_PATH)
rider_costs = pd.read_csv(RIDER_COST_PATH)

# 1. Join refunds (negative gmv) onto their original delivered order
ref = refunded[["parent_order_id", "gmv"]].rename(
    columns={"parent_order_id": "order_id", "gmv": "refund_gmv"}
)
df = delivered.merge(ref, on="order_id", how="left", validate="one_to_one")
df["refund_gmv"] = df["refund_gmv"].fillna(0.0)
df["net_gmv"] = df["gmv"] + df["refund_gmv"]
assert np.isclose(df["refund_gmv"].sum(), refunded["gmv"].sum()), (
    "Unmatched refund rows found in orders_refunded.csv"
)

# 2. Join night_enabled (from stores) and hourly rider cost
if "night_enabled" not in df.columns:
    df = df.merge(
        stores[["store_id", "night_enabled"]],
        on="store_id",
        how="left",
        validate="many_to_one",
    )
assert df["night_enabled"].notna().all(), "Missing night_enabled for at least one store"

rider_lookup = rider_costs.rename(
    columns={"hour": "order_hour_ist", "rider_cost_per_order": "rider_cost"}
)
df = df.merge(
    rider_lookup[["order_hour_ist", "rider_cost"]],
    on="order_hour_ist",
    how="left",
    validate="many_to_one",
)
assert df["rider_cost"].notna().all(), "Missing rider cost for at least one hour"

# 3. Per-order revenue and variable costs (22% margin reversal on refunded GMV)
df["net_revenue"] = TAKE_RATE * (df["net_gmv"] - df["discount"]) + df["delivery_fee"]
df["packaging_cost"] = PACKAGING_COST
df["cm_before_fixed"] = df["net_revenue"] - df["rider_cost"] - df["packaging_cost"]

# 4. Spread ₹2,300/store-night across post-launch night orders (hours 0, 1, 2, 3)
df["is_post_launch"] = pd.to_datetime(df["order_date_ist"]) >= LAUNCH_DATE
is_billable_night = (
    df["is_post_launch"]
    & df["night_enabled"].astype(bool)
    & df["order_hour_ist"].between(0, 3)
)

orders_that_night = (
    df.loc[is_billable_night]
    .groupby(["store_id", "order_date_ist"])["order_id"]
    .transform("count")
)
df["night_store_cost_alloc"] = 0.0
df.loc[is_billable_night, "night_store_cost_alloc"] = (
    NIGHT_STORE_FIXED_COST / orders_that_night
)

df["cm_per_order"] = df["cm_before_fixed"] - df["night_store_cost_alloc"]

# 5. Map hours into explicit hour bands
conditions = [
    df["order_hour_ist"].between(0, 3),
    df["order_hour_ist"].between(4, 5),
    df["order_hour_ist"].between(6, 21),
    df["order_hour_ist"].between(22, 23),
]
labels = ["Night (00-03)", "Closed/Gap (04-05)", "Day (06-21)", "Late Eve (22-23)"]
df["hour_band"] = np.select(conditions, labels, default="Unknown")

def summarize(data, group_cols):
    return (
        data.groupby(group_cols, as_index=False)
        .agg(
            orders=("order_id", "count"),
            gmv=("gmv", "mean"),
            refund_gmv=("refund_gmv", "mean"),
            net_gmv=("net_gmv", "mean"),
            discount=("discount", "mean"),
            net_revenue=("net_revenue", "mean"),
            rider_cost=("rider_cost", "mean"),
            packaging_cost=("packaging_cost", "mean"),
            cm_before_fixed=("cm_before_fixed", "mean"),
            night_store_cost_alloc=("night_store_cost_alloc", "mean"),
            cm_per_order=("cm_per_order", "mean"),
            total_cm=("cm_per_order", "sum"),
        )
    )

post = df.loc[df["is_post_launch"]]
print("\n=== By Hour Band ===")
print(summarize(post, ["hour_band"]).round(2).to_string(index=False))
print("\n=== By City ===")
print(summarize(post, ["city"]).round(2).to_string(index=False))
print("\n=== By Hour Band x City ===")
print(summarize(post, ["hour_band", "city"]).round(2).to_string(index=False))

# 6. Store-night calendar + fixed-cost reconciliation
night_stores = sorted(stores.loc[stores["night_enabled"].astype(bool), "store_id"].unique())
post_dates = sorted(post["order_date_ist"].unique())
calendar = pd.MultiIndex.from_product(
    [night_stores, post_dates], names=["store_id", "order_date_ist"]
).to_frame(index=False)

active_nights = (
    df.loc[is_billable_night]
    .groupby(["store_id", "order_date_ist"], as_index=False)
    .agg(night_orders=("order_id", "count"))
)
store_night_cal = calendar.merge(
    active_nights, on=["store_id", "order_date_ist"], how="left", validate="one_to_one"
)
store_night_cal["night_orders"] = store_night_cal["night_orders"].fillna(0).astype(int)
store_night_cal["fixed_cost"] = NIGHT_STORE_FIXED_COST

active_count = (store_night_cal["night_orders"] > 0).sum()
zero_count = (store_night_cal["night_orders"] == 0).sum()
assert np.isclose(df["night_store_cost_alloc"].sum(), active_count * NIGHT_STORE_FIXED_COST), (
    "Allocated night store cost does not match active store-nights"
)

# 7. Direct M2 verdict + edge-case count
night_post = post.loc[post["hour_band"] == "Night (00-03)"]
print(f"\nActive store-nights: {active_count} / {len(store_night_cal)} (zero-order: {zero_count})")
print(f"Negative (net_gmv - discount) orders: {(df['net_gmv'] - df['discount'] < 0).sum()}")
print(
    f"Night CM before fixed: INR {night_post['cm_before_fixed'].mean():,.2f}/order | "
    f"after fixed: INR {night_post['cm_per_order'].mean():,.2f}/order | "
    f"margin-positive? {'YES' if night_post['cm_per_order'].mean() > 0 else 'NO'}"
)

# 8. Save outputs for downstream M3 / charts
OUT_ORDERS = ROOT / "data" / "processed" / "orders_unit_economics.csv"
OUT_CAL = ROOT / "data" / "processed" / "store_night_calendar.csv"  
OUT_ORDERS.parent.mkdir(parents=True, exist_ok=True)
OUT_CAL.parent.mkdir(parents=True, exist_ok=True)

df.to_csv(OUT_ORDERS, index=False)
store_night_cal.to_csv(OUT_CAL, index=False)
print(f"Saved: {OUT_ORDERS.relative_to(ROOT)} and {OUT_CAL.relative_to(ROOT)}")
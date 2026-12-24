from pathlib import Path
import numpy as np
import pandas as pd


ROOT = Path(__file__).resolve().parent.parent
ORDERS_PATH = ROOT / "data" / "processed" / "orders_unit_economics.csv"
CAL_PATH = ROOT / "data" / "processed" / "store_night_calendar.csv"
STORES_PATH = ROOT / "data" / "raw" / "stores.csv"
EA_PATH = ROOT / "data" / "raw" / "experiment_assignment.csv"
RAW_ORDERS_PATH = ROOT / "data" / "raw" / "orders.csv"
APP_DIR = ROOT / "data" / "app"
APP_DIR.mkdir(parents=True, exist_ok=True)

LAUNCH_DATE = pd.Timestamp("2026-09-28")

# Load verified M2 tables
df = pd.read_csv(ORDERS_PATH, dtype={"order_id": str, "customer_id": str, "store_id": str})
cal = pd.read_csv(CAL_PATH, dtype={"store_id": str, "order_date_ist": str})
stores = pd.read_csv(STORES_PATH, dtype={"store_id": str})
ea = pd.read_csv(EA_PATH, dtype=str)

for col in ["customer_id", "experiment_group", "assigned_at"]:
    ea[col] = ea[col].str.strip()

# Core sanity checks
df["is_night"] = df["is_night"].astype(bool)
df["is_post_launch"] = df["is_post_launch"].astype(bool)
df["is_on_time"] = df["is_on_time"].astype(bool)
df["night_enabled"] = df["night_enabled"].astype(bool)

assert df["order_id"].is_unique, "Duplicate order_id in orders_unit_economics.csv"
assert (df["is_night"] == df["order_hour_ist"].between(0, 3)).all(), "is_night mismatch vs hour 0-3"
assert (
    df["is_post_launch"] == (pd.to_datetime(df["order_date_ist"]) >= LAUNCH_DATE)
).all(), "is_post_launch mismatch vs 2026-09-28"
assert ea["customer_id"].is_unique, "Duplicate customer_id in experiment_assignment.csv"

on_time_mismatch = (df["is_on_time"] != (df["delivered_minutes"] <= df["promised_minutes"])).sum()
if on_time_mismatch > 0:
    print(f"[WARN] is_on_time mismatches vs (delivered <= promised): {on_time_mismatch}")

post = df.loc[df["is_post_launch"]].copy()
night_post = post.loc[post["is_night"]].copy()
day_post = post.loc[~post["is_night"]].copy()  # per questions.md: everything outside 00-04 IST

assert np.isclose(day_post["night_store_cost_alloc"].sum(), 0.0), "Fixed night cost leaked onto day orders"

cal_with_city = cal.merge(stores[["store_id", "city"]], on="store_id", how="left", validate="many_to_one")
total_fixed_cost = float(cal["fixed_cost"].sum())
zero_order_nights = int((cal["night_orders"] == 0).sum())

# =========================================================================
# Q1 - Q12 ANSWERS
# =========================================================================
print("=" * 72)
print("ZIPPTO NIGHT OWL — M3 BUSINESS QUESTIONS (Q1-Q12)")
print("=" * 72)

# Q1: Delivered orders after cleaning (all 16 weeks)
q1_delivered = len(df)
print(f"\nQ1. Delivered orders (all 16 weeks, cleaned): {q1_delivered:,}")

# Q2: Net GMV by city since launch, ranked
q2 = (
    post.groupby("city", as_index=False)
    .agg(
        orders=("order_id", "count"),
        gmv=("gmv", "sum"),
        refund_gmv=("refund_gmv", "sum"),
        net_gmv=("net_gmv", "sum"),
    )
    .sort_values("net_gmv", ascending=False)
    .reset_index(drop=True)
)
q2["rank"] = np.arange(1, len(q2) + 1)
print("\nQ2. Net GMV by city since launch (ranked):")
print(q2[["rank", "city", "orders", "gmv", "refund_gmv", "net_gmv"]].round(2).to_string(index=False))

# Q3: Night order share since launch (%)
q3_night_share = len(night_post) / len(post) * 100
print(
    f"\nQ3. Night order share since launch: {q3_night_share:.2f}% "
    f"({len(night_post):,} night / {len(post):,} total post-launch)"
)

# Q4: Average order value (GMV) — night vs day since launch
q4_night_aov = night_post["gmv"].mean()
q4_day_aov = day_post["gmv"].mean()
print(
    f"\nQ4. AOV (GMV) since launch: Night = INR {q4_night_aov:,.2f} | "
    f"Day (06-23) = INR {q4_day_aov:,.2f}"
)

# Q5: On-time % — night vs day since launch
q5_night_ot = night_post["is_on_time"].mean() * 100
q5_day_ot = day_post["is_on_time"].mean() * 100
print(
    f"\nQ5. On-time % since launch: Night = {q5_night_ot:.2f}% | "
    f"Day (06-23) = {q5_day_ot:.2f}%"
)
q5_city = (
    post.assign(period=np.where(post["is_night"], "Night (00-03)", "Day (06-23)"))
    .groupby(["period", "city"], as_index=False)
    .agg(orders=("order_id", "count"), on_time_pct=("is_on_time", lambda s: s.mean() * 100))
)
print(q5_city.round(2).to_string(index=False))

# Q6: Contribution margin per order — night vs day since launch (incl. zero-order store-nights)
q6_night_cm_bf = night_post["cm_before_fixed"].mean()
q6_night_cm = (night_post["cm_before_fixed"].sum() - total_fixed_cost) / len(night_post)
q6_day_cm = day_post["cm_per_order"].mean()
print(
    f"\nQ6. CM per order since launch (store-nights: {len(cal)}, zero-order: {zero_order_nights}, "
    f"fixed cost total: INR {total_fixed_cost:,.2f}):"
)
print(
    f"    Night (00-03): INR {q6_night_cm:,.2f}/order "
    f"(before fixed: INR {q6_night_cm_bf:,.2f}, fixed alloc: INR {total_fixed_cost / len(night_post):,.2f})"
)
print(f"    Day (06-23):   INR {q6_day_cm:,.2f}/order")
print(
    f"    Check order-level mean vs calendar-inclusive night CM: "
    f"{night_post['cm_per_order'].mean():.4f} vs {q6_night_cm:.4f}"
)

# Q7: City with most negative CM per night order
city_sn = (
    cal_with_city.groupby("city", as_index=False)
    .agg(store_nights=("fixed_cost", "count"), city_fixed_cost=("fixed_cost", "sum"))
)
q7 = (
    night_post.groupby("city", as_index=False)
    .agg(
        night_orders=("order_id", "count"),
        cm_before_fixed=("cm_before_fixed", "mean"),
        cm_before_fixed_total=("cm_before_fixed", "sum"),
    )
    .merge(city_sn, on="city", how="left", validate="one_to_one")
)
q7["fixed_alloc_per_order"] = q7["city_fixed_cost"] / q7["night_orders"]
q7["cm_per_order"] = (q7["cm_before_fixed_total"] - q7["city_fixed_cost"]) / q7["night_orders"]
q7["total_cm"] = q7["cm_before_fixed_total"] - q7["city_fixed_cost"]
q7["orders_per_store_night"] = q7["night_orders"] / q7["store_nights"]
q7["breakeven_orders_per_store_night"] = (q7["city_fixed_cost"] / q7["store_nights"]) / q7["cm_before_fixed"]
q7 = q7.sort_values("cm_per_order", ascending=True).reset_index(drop=True)
print(f"\nQ7. Most negative city CM per night order: {q7.loc[0, 'city']} (INR {q7.loc[0, 'cm_per_order']:,.2f}/order)")
print(
    q7[
        ["city", "night_orders", "cm_before_fixed", "fixed_alloc_per_order", "cm_per_order",
         "total_cm", "orders_per_store_night", "breakeven_orders_per_store_night"]
    ].round(2).to_string(index=False)
)

# Q8: Night repeat rate (of customers with >= 1 night order since launch, % with >= 2)
night_cust = night_post.groupby("customer_id", as_index=False).agg(night_orders=("order_id", "count"))
q8_total_cust = len(night_cust)
q8_repeat_cust = int((night_cust["night_orders"] >= 2).sum())
q8_repeat_rate = q8_repeat_cust / q8_total_cust * 100
print(
    f"\nQ8. Night repeat rate since launch: {q8_repeat_rate:.2f}% "
    f"({q8_repeat_cust:,} / {q8_total_cust:,} active night customers placed >= 2 orders; "
    f"avg = {night_cust['night_orders'].mean():.2f}, median = {night_cust['night_orders'].median():.1f})"
)

# Q9: Refund rate (refunded GMV as % of GMV) — night vs day since launch
q9_night_gmv_pct = abs(night_post["refund_gmv"].sum()) / night_post["gmv"].sum() * 100
q9_day_gmv_pct = abs(day_post["refund_gmv"].sum()) / day_post["gmv"].sum() * 100
q9_night_cnt_pct = (night_post["refund_gmv"] < 0).mean() * 100
q9_day_cnt_pct = (day_post["refund_gmv"] < 0).mean() * 100
print(
    f"\nQ9. Refund rate (abs(refund_gmv) / gmv) since launch:\n"
    f"    Night (00-03): {q9_night_gmv_pct:.2f}% of GMV  (order-count refund rate: {q9_night_cnt_pct:.2f}%)\n"
    f"    Day (06-23):   {q9_day_gmv_pct:.2f}% of GMV  (order-count refund rate: {q9_day_cnt_pct:.2f}%)"
)

# Q10 & Q11: Cross-check raw orders.csv (confirm against docs/data_quality_log.md!)
raw_orders = pd.read_csv(RAW_ORDERS_PATH, dtype={"order_id": str, "created_at": str, "status": str})
raw_ts = raw_orders["created_at"].fillna("").str.strip()
raw_utc_count = int(raw_ts.str.endswith(("Z", "+00:00", "+0000")).sum())
exact_dupes = int(raw_orders.duplicated().sum())
id_dupes = int(raw_orders["order_id"].duplicated().sum())
print(
    f"\nQ10 & Q11. Raw orders.csv diagnostics (verify against docs/data_quality_log.md):\n"
    f"    Raw row count: {len(raw_orders):,}\n"
    f"    Exact duplicate rows: {exact_dupes:,} | Duplicate order_id rows: {id_dupes:,}\n"
    f"    Raw rows ending in Z / +00:00 / +0000: {raw_utc_count:,}\n"
    f"    (Delivered cleaned rows with was_utc=True: {int(df['was_utc'].astype(bool).sum()):,})"
)

# Q12: Experiment — night orders per assigned user (free_delivery vs control) & % lift
ea_night = ea.merge(night_cust, on="customer_id", how="left", validate="one_to_one")
ea_night["night_orders"] = ea_night["night_orders"].fillna(0).astype(int)
unassigned_night_orders = int((~night_post["customer_id"].isin(ea["customer_id"])).sum())
unassigned_night_cust = int((~night_cust["customer_id"].isin(ea["customer_id"])).sum())
q12 = ea_night.groupby("experiment_group")["night_orders"].agg(["count", "sum", "mean"])
ctrl_m = q12.loc["control", "mean"]
treat_m = q12.loc["free_delivery", "mean"]
lift_abs = treat_m - ctrl_m
lift_pct = (treat_m / ctrl_m - 1) * 100
print("\nQ12. Night orders per assigned user since launch:")
print(q12.to_string())
print(
    f"    Abs lift: +{lift_abs:.4f} orders/user | Relative lift: {lift_pct:+.2f}%\n"
    f"    Unassigned post-launch night orders: {unassigned_night_orders:,} "
    f"({unassigned_night_cust:,} customers not in experiment_assignment.csv)"
)

# =========================================================================
# EXPORT LIGHTWEIGHT PRE-AGGREGATED CSVs FOR STREAMLIT (data/app/)
# =========================================================================
# 1. Hourly waterfall (post-launch)
hourly_wf = (
    post.groupby("order_hour_ist", as_index=False)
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
        on_time_pct=("is_on_time", lambda s: s.mean() * 100),
    )
)
hourly_wf.to_csv(APP_DIR / "hourly_waterfall.csv", index=False)

# 2. Hour band x City summary (post-launch)
band_city = (
    post.groupby(["hour_band", "city"], as_index=False)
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
        on_time_pct=("is_on_time", lambda s: s.mean() * 100),
    )
    .merge(city_sn[["city", "store_nights"]], on="city", how="left")
)
is_night_band = band_city["hour_band"] == "Night (00-03)"
band_city["orders_per_store_night"] = np.where(is_night_band, band_city["orders"] / band_city["store_nights"], np.nan)
band_city["breakeven_orders_per_store_night"] = np.where(is_night_band, 2300.0 / band_city["cm_before_fixed"], np.nan)
band_city.loc[~is_night_band, "store_nights"] = np.nan
band_city.to_csv(APP_DIR / "band_city_summary.csv", index=False)

# 3. Night performance by individual store (post-launch)
store_sn = cal_with_city.groupby(["city", "store_id"], as_index=False).agg(
    store_nights=("fixed_cost", "count"),
    store_fixed_cost=("fixed_cost", "sum"),
)
night_store = (
    night_post.groupby(["city", "store_id"], as_index=False)
    .agg(
        orders=("order_id", "count"),
        gmv=("gmv", "mean"),
        cm_before_fixed=("cm_before_fixed", "mean"),
        cm_before_fixed_total=("cm_before_fixed", "sum"),
        on_time_pct=("is_on_time", lambda s: s.mean() * 100),
    )
    .merge(store_sn, on=["city", "store_id"], how="right")
)
night_store["orders"] = night_store["orders"].fillna(0).astype(int)
night_store["cm_before_fixed_total"] = night_store["cm_before_fixed_total"].fillna(0.0)
night_store["fixed_alloc_per_order"] = np.where(
    night_store["orders"] > 0, night_store["store_fixed_cost"] / night_store["orders"], np.nan
)
night_store["total_cm"] = night_store["cm_before_fixed_total"] - night_store["store_fixed_cost"]
night_store["cm_per_order"] = np.where(
    night_store["orders"] > 0, night_store["total_cm"] / night_store["orders"], np.nan
)
night_store["orders_per_store_night"] = night_store["orders"] / night_store["store_nights"]
night_store["breakeven_orders_per_store_night"] = (
    (night_store["store_fixed_cost"] / night_store["store_nights"]) / night_store["cm_before_fixed"]
)
night_store = night_store.sort_values("cm_per_order", ascending=False)
night_store.to_csv(APP_DIR / "night_by_store.csv", index=False)

# 4. Daily trends across all 16 weeks (pre + post, night vs day)
daily_trends = (
    df.assign(period_band=np.where(df["is_night"], "Night (00-03)", "Day (06-23)"))
    .groupby(["order_date_ist", "is_post_launch", "period_band"], as_index=False)
    .agg(
        orders=("order_id", "count"),
        gmv_total=("gmv", "sum"),
        refund_gmv_total=("refund_gmv", "sum"),
        net_gmv_total=("net_gmv", "sum"),
        cm_before_fixed_total=("cm_before_fixed", "sum"),
        fixed_alloc_total=("night_store_cost_alloc", "sum"),
        total_cm=("cm_per_order", "sum"),
        on_time_pct=("is_on_time", lambda s: s.mean() * 100),
    )
)
daily_trends.to_csv(APP_DIR / "daily_trends.csv", index=False)

# 5. M3 Q1-Q12 headline table (Q10 & Q11 flagged for log confirmation)
m3_rows = [
    ("Q1", "Delivered orders (all 16 weeks)", f"{q1_delivered:,}"),
    ("Q2", "Top city net GMV (post-launch)", f"{q2.loc[0, 'city']} (INR {q2.loc[0, 'net_gmv']:,.2f})"),
    ("Q3", "Night order share (post-launch)", f"{q3_night_share:.2f}%"),
    ("Q4", "AOV Night vs Day (post-launch)", f"Night INR {q4_night_aov:,.2f} | Day INR {q4_day_aov:,.2f}"),
    ("Q5", "On-time % Night vs Day (post-launch)", f"Night {q5_night_ot:.2f}% | Day {q5_day_ot:.2f}%"),
    ("Q6", "CM/order Night vs Day (incl. 0-order nights)", f"Night INR {q6_night_cm:,.2f} | Day INR {q6_day_cm:,.2f}"),
    ("Q7", "Most negative city CM/night order", f"{q7.loc[0, 'city']} (INR {q7.loc[0, 'cm_per_order']:,.2f})"),
    ("Q8", "Night repeat rate (>=2 orders)", f"{q8_repeat_rate:.2f}%"),
    ("Q9", "Refund rate GMV% Night vs Day", f"Night {q9_night_gmv_pct:.2f}% | Day {q9_day_gmv_pct:.2f}%"),
    ("Q10", "Duplicate rows removed (confirm in log)", f"exact={exact_dupes:,} | dup_order_id={id_dupes:,}"),
    ("Q11", "Raw UTC timestamp rows (confirm in log)", f"{raw_utc_count:,}"),
    ("Q12", "Free delivery lift (night orders/user)", f"{treat_m:.4f} vs {ctrl_m:.4f} ({lift_pct:+.2f}%)"),
]
pd.DataFrame(m3_rows, columns=["question", "metric", "answer"]).to_csv(APP_DIR / "m3_summary.csv", index=False)

print(f"\nExported 5 CSVs to: {APP_DIR.relative_to(ROOT)}")
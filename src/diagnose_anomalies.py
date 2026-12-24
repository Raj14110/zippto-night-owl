import pandas as pd

orders = pd.read_csv("data/raw/orders.csv")

# 1. Non-exact duplicate order_id breakdown
exact_dups = int(orders.duplicated().sum())
after_exact = orders.drop_duplicates(keep="first")
pairs = after_exact[after_exact.duplicated(subset=["order_id"], keep=False)].copy()

CITY_MAP = {
    "bengaluru": "Bengaluru", "bangalore": "Bengaluru", "blr": "Bengaluru",
    "mumbai": "Mumbai", "bombay": "Mumbai",
    "gurugram": "Gurugram", "gurgaon": "Gurugram",
    "hyderabad": "Hyderabad", "hyd": "Hyderabad",
}
pairs["city_clean"] = pairs["city"].astype(str).str.strip().str.lower().map(CITY_MAP)
p_utc = pairs["created_at"].astype(str).str.endswith("Z")
p_utc_ts = (
    pd.to_datetime(pairs.loc[p_utc, "created_at"], utc=True)
    .dt.tz_localize(None)
    .astype("datetime64[ns]")
    + pd.Timedelta(hours=5, minutes=30)
)
p_ist_ts = pd.to_datetime(pairs.loc[~p_utc, "created_at"]).astype("datetime64[ns]")
pairs["created_at_ist"] = pd.concat([p_utc_ts, p_ist_ts]).reindex(pairs.index)

diff_city = pairs.groupby("order_id")["city"].nunique().gt(1)
diff_ts = pairs.groupby("order_id")["created_at"].nunique().gt(1)

print("=== 1. DUPLICATES ===")
print(f"Total extra order_id rows : {len(orders) - orders['order_id'].nunique():,}")
print(f"Exact duplicates          : {exact_dups:,}")
print(f"Non-exact dup pairs       : {pairs['order_id'].nunique():,} ({len(pairs):,} rows)")
print(f"  Raw city differs        : {diff_city.sum():,} (city only: {(diff_city & ~diff_ts).sum():,})")
print(f"  Raw created_at differs  : {diff_ts.sum():,} (ts only: {(~diff_city & diff_ts).sum():,})")
print(f"  Both differ (overlap)   : {(diff_city & diff_ts).sum():,}")
print(f"  Still differ after clean: city={pairs.groupby('order_id')['city_clean'].nunique().gt(1).sum()}, "
      f"ist={pairs.groupby('order_id')['created_at_ist'].nunique().gt(1).sum()}")

# 2. UTC vs IST by source_system + hourly curve check
is_utc = orders["created_at"].astype(str).str.endswith("Z")
orders["city_clean"] = orders["city"].astype(str).str.strip().str.lower().map(CITY_MAP)
o_utc_ts = (
    pd.to_datetime(orders.loc[is_utc, "created_at"], utc=True)
    .dt.tz_localize(None)
    .astype("datetime64[ns]")
    + pd.Timedelta(hours=5, minutes=30)
)
o_ist_ts = pd.to_datetime(orders.loc[~is_utc, "created_at"]).astype("datetime64[ns]")
orders["created_at_ist"] = pd.concat([o_utc_ts, o_ist_ts]).reindex(orders.index)

print("\n=== 2. UTC vs IST ===")
print(pd.crosstab(orders["source_system"], is_utc, colnames=["ends_with_Z"], margins=True))
raw_naive = pd.to_datetime(orders["created_at"].str.replace("T", " ", regex=False).str.replace("Z", "", regex=False))
before = pd.crosstab(raw_naive.dt.hour, orders["source_system"], normalize="columns") * 100
after = pd.crosstab(orders["created_at_ist"].dt.hour, orders["source_system"], normalize="columns") * 100
print(f"Max hourly share diff (app vs legacy_pos): {(before['app'] - before['legacy_pos']).abs().max():.2f} pp -> "
      f"{(after['app'] - after['legacy_pos']).abs().max():.2f} pp")

# 3. Refund +6h shift check
core_cols = [
    "order_id", "customer_id", "store_id", "rider_id", "city_clean",
    "created_at_ist", "status", "gmv", "discount", "delivery_fee",
    "promo_code", "promised_minutes", "delivered_minutes", "is_test",
]
clean = orders.drop_duplicates(subset=core_cols, keep="first")
clean = clean[~clean["is_test"]]
delivered = clean[clean["status"] == "DELIVERED"]
refunded = clean[clean["status"] == "REFUNDED"].copy()

refunded["parent_order_id"] = refunded["order_id"].str.replace(r"-R$", "", regex=True)
refunded["parent_ts"] = refunded["parent_order_id"].map(delivered.set_index("order_id")["created_at_ist"])
lag_h = (refunded["created_at_ist"] - refunded["parent_ts"]).dt.total_seconds() / 3600

launch = pd.Timestamp("2026-09-28 00:00:00")
p_night = refunded["parent_ts"].dt.hour < 4 # order at night(before 4 am)
r_night = refunded["created_at_ist"].dt.hour < 4 # refund at night(defore 4 am)
p_post = refunded["parent_ts"] >= launch
r_post = refunded["created_at_ist"] >= launch

print("\n=== 3. REFUND +6H SHIFT ===")
print(f"Refund rows: {len(refunded):,} | Matched 1-to-1 to DELIVERED parent: {refunded['parent_ts'].notna().sum():,}")
print(f"All end with '-R': {refunded['order_id'].str.endswith('-R').all()}")
print(f"Timestamp lag (hours): min={lag_h.min()}, max={lag_h.max()}, mean={lag_h.mean()}")
print(f"order at night refund at day    : {(p_night & ~r_night).sum():,}")
print(f"order at day refund at night    : {(~p_night & r_night).sum():,}")
print(f"ordered pre-launch -> refunded post-launch     : {(~p_post & r_post).sum():,}")
sample = refunded[p_night].iloc[0]
print(f"Sample pair: {sample['parent_order_id']} ({sample['parent_ts']}) -> {sample['order_id']} ({sample['created_at_ist']})")
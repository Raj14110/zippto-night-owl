from pathlib import Path
import pandas as pd

RAW_DIR = Path("data/raw")
PROCESSED_DIR = Path("data/processed")
LOG_PATH = Path("docs/data_quality_log.md")

CITY_MAP = {
    "bengaluru": "Bengaluru",
    "bangalore": "Bengaluru",
    "blr": "Bengaluru",
    "mumbai": "Mumbai",
    "bombay": "Mumbai",
    "gurugram": "Gurugram",
    "gurgaon": "Gurugram",
    "hyderabad": "Hyderabad",
    "hyd": "Hyderabad",
}

LAUNCH_IST = pd.Timestamp("2026-09-28 00:00:00")


def main():
    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    LOG_PATH.parent.mkdir(parents=True, exist_ok=True)

    # 1. Load raw tables (never modify data/raw/)
    orders = pd.read_csv(RAW_DIR / "orders.csv")
    customers = pd.read_csv(RAW_DIR / "customers.csv")
    stores = pd.read_csv(RAW_DIR / "stores.csv")
    riders = pd.read_csv(RAW_DIR / "riders.csv")
    exp = pd.read_csv(RAW_DIR / "experiment_assignment.csv")

    raw_rows = len(orders)
    raw_unique_ids = orders["order_id"].nunique()
    raw_exact_dups = int(orders.duplicated().sum())
    raw_city_variants = orders["city"].nunique()
    raw_test_rows = int(orders["is_test"].sum())

    # 2. Identify UTC timestamps ('Z' suffix) and verify match with legacy_pos
    is_utc = orders["created_at"].astype(str).str.endswith("Z")
    raw_utc_rows = int(is_utc.sum())
    raw_legacy_rows = int((orders["source_system"] == "legacy_pos").sum())
    assert raw_utc_rows == raw_legacy_rows, "UTC suffix does not match legacy_pos!"

    raw_naive = pd.to_datetime(
        orders["created_at"].str.replace("T", " ", regex=False).str.replace("Z", "", regex=False)
    )
    before_ct = pd.crosstab(raw_naive.dt.hour, orders["source_system"], normalize="columns") * 100
    max_diff_before = (before_ct["app"] - before_ct["legacy_pos"]).abs().max()

    # 3. Standardize city names (strip trailing spaces + lowercase + map)
    df = orders.copy()
    df["city_raw"] = df["city"]
    df["city"] = df["city"].astype(str).str.strip().str.lower().map(CITY_MAP)
    assert df["city"].isna().sum() == 0, "Found unmapped city string!"

    # 4. Convert all timestamps to IST (UTC+05:30; India has no DST)
    utc_ts = (
        pd.to_datetime(df.loc[is_utc, "created_at"], utc=True)
        .dt.tz_localize(None)
        .astype("datetime64[ns]")
        + pd.Timedelta(hours=5, minutes=30)
    )
    ist_ts = pd.to_datetime(df.loc[~is_utc, "created_at"]).astype("datetime64[ns]")
    df["created_at_ist"] = pd.concat([utc_ts, ist_ts]).reindex(df.index)
    df["was_utc"] = is_utc
    assert df["created_at_ist"].isna().sum() == 0, "Failed to parse some timestamps!"

    after_ct = pd.crosstab(df["created_at_ist"].dt.hour, df["source_system"], normalize="columns") * 100
    max_diff_after = (after_ct["app"] - after_ct["legacy_pos"]).abs().max()

    # 5. Deduplicate AFTER standardizing city and IST timestamp
    # Sort so 'app' rows are kept preferentially over 'legacy_pos' when both exist
    df = df.sort_values(by=["order_id", "source_system", "was_utc"], ascending=[True, True, True])
    core_cols = [
        "order_id", "customer_id", "store_id", "rider_id", "city",
        "created_at_ist", "status", "gmv", "discount", "delivery_fee",
        "promo_code", "promised_minutes", "delivered_minutes", "is_test",
    ]
    dup_mask = df.duplicated(subset=core_cols, keep="first")
    removed_dups = df.loc[dup_mask].copy()
    df_dedup = df.loc[~dup_mask].copy()

    dups_removed_total = len(removed_dups)
    dups_removed_format_shifted = dups_removed_total - raw_exact_dups
    dups_removed_by_status = removed_dups["status"].value_counts().to_dict()
    dups_removed_test = int(removed_dups["is_test"].sum())
    assert df_dedup["order_id"].is_unique, "Conflicting duplicate order_ids remain!"

    # 6. Remove QA / test orders
    test_removed = int(df_dedup["is_test"].sum())
    test_removed_by_status = df_dedup.loc[df_dedup["is_test"], "status"].value_counts().to_dict()
    df_clean = df_dedup.loc[~df_dedup["is_test"]].copy()

    # 7. Referential integrity checks
    assert df_clean["customer_id"].isin(customers["customer_id"]).all(), "Unknown customer_id!"
    assert df_clean["store_id"].isin(stores["store_id"]).all(), "Unknown store_id!"
    assert df_clean["rider_id"].isin(riders["rider_id"]).all(), "Unknown rider_id!"
    assert df_clean["customer_id"].isin(exp["customer_id"]).all(), "Customer missing from experiment!"

    check_m = (
        df_clean[["city", "store_id", "rider_id", "customer_id"]]
        .merge(stores[["store_id", "city"]], on="store_id", suffixes=("", "_store"))
        .merge(riders[["rider_id", "city"]], on="rider_id", suffixes=("", "_rider"))
        .merge(customers[["customer_id", "city"]], on="customer_id", suffixes=("", "_cust"))
    )
    assert (check_m["city"] == check_m["city_store"]).all(), "Order/store city mismatch!"
    assert (check_m["city"] == check_m["city_rider"]).all(), "Order/rider city mismatch!"
    assert (check_m["city"] == check_m["city_cust"]).all(), "Order/customer city mismatch!"

    # 8. Split into Delivered, Refunded, and Cancelled tables
    delivered = df_clean[df_clean["status"] == "DELIVERED"].copy()
    refunded = df_clean[df_clean["status"] == "REFUNDED"].copy()
    cancelled = df_clean[df_clean["status"] == "CANCELLED"].copy()

    assert (delivered["gmv"] > 0).all(), "Non-positive GMV in DELIVERED!"
    assert delivered["delivered_minutes"].notna().all(), "Null delivered_minutes in DELIVERED!"
    assert (refunded["gmv"] < 0).all(), "Non-negative GMV in REFUNDED!"
    assert refunded["order_id"].str.endswith("-R").all(), "REFUNDED order_id missing -R suffix!"

    delivered["order_hour_ist"] = delivered["created_at_ist"].dt.hour
    delivered["order_date_ist"] = delivered["created_at_ist"].dt.date.astype(str)
    delivered["is_night"] = delivered["order_hour_ist"] < 4
    delivered["is_post_launch"] = delivered["created_at_ist"] >= LAUNCH_IST
    delivered["is_on_time"] = delivered["delivered_minutes"] <= delivered["promised_minutes"]

    # Link every refund row 1-to-1 to its parent DELIVERED order
    refunded["parent_order_id"] = refunded["order_id"].str.replace(r"-R$", "", regex=True)
    parent_lookup = delivered[[
        "order_id", "created_at_ist", "order_hour_ist", "order_date_ist",
        "is_night", "is_post_launch",
    ]].rename(columns={
        "order_id": "parent_order_id",
        "created_at_ist": "parent_created_at_ist",
        "order_hour_ist": "parent_order_hour_ist",
        "order_date_ist": "parent_order_date_ist",
    })
    refunded = refunded.merge(
        parent_lookup, on="parent_order_id", how="left", validate="one_to_one"
    )
    assert refunded["parent_created_at_ist"].notna().all(), "Orphan refund found!"

    lag_hours = (refunded["created_at_ist"] - refunded["parent_created_at_ist"]).dt.total_seconds() / 3600
    misplaced_night_to_day = int((refunded["is_night"] & (refunded["created_at_ist"].dt.hour >= 4)).sum())
    misplaced_day_to_night = int((~refunded["is_night"] & (refunded["created_at_ist"].dt.hour < 4)).sum())
    misplaced_pre_to_post = int((~refunded["is_post_launch"] & (refunded["created_at_ist"] >= LAUNCH_IST)).sum())

    assert (
        len(delivered) + len(refunded) + len(cancelled) + test_removed + dups_removed_total
        == raw_rows
    ), "Row accounting mismatch!"

    # 9. Save cleaned datasets
    delivered.to_csv(PROCESSED_DIR / "orders_delivered.csv", index=False)
    refunded.to_csv(PROCESSED_DIR / "orders_refunded.csv", index=False)
    cancelled.to_csv(PROCESSED_DIR / "orders_cancelled.csv", index=False)

    # 10. Write before/after data quality log
    log_text = f"""# M1 Data Quality & Cleaning Log

## Before vs. After Summary (`orders.csv`, v1.1)

| Metric / Issue | Before Cleaning | Action Taken | After Cleaning |
| --- | ---: | --- | ---: |
| Total raw rows | {raw_rows:,} | Standardize, deduplicate, remove test rows, split by status | {len(delivered) + len(refunded) + len(cancelled):,} (active clean rows) |
| Unique `order_id`s | {raw_unique_ids:,} | — | {len(delivered) + len(refunded) + len(cancelled):,} (unique) |
| Exact duplicate rows | {raw_exact_dups:,} | Removed after city/IST standardization | 0 |
| Format-shifted duplicate `order_id` rows | {dups_removed_format_shifted:,} | Collapsed after stripping/mapping city & converting UTC→IST | 0 |
| **Total duplicate rows removed (Q10)** | **{dups_removed_total:,}** | Kept `app` copy preferentially over `legacy_pos` | **0** |
| Raw rows stamped in UTC (`legacy_pos`, `Z`) **(Q11)** | **{raw_utc_rows:,}** | Converted UTC → IST (+05:30; no DST) | 0 (all in IST) |
| City name variants | {raw_city_variants} | `.str.strip().str.lower().map(CITY_MAP)` | 4 canonical cities |
| QA/test rows (`is_test == True`) | {raw_test_rows:,} raw ({test_removed:,} unique) | Excluded ({dups_removed_test} duplicate test rows removed in dedup) | 0 |
| `DELIVERED` orders (clean) | — | Kept in `orders_delivered.csv` | **{len(delivered):,}** |
| `REFUNDED` rows (negative GMV, `-R` suffix) | — | Kept separately in `orders_refunded.csv`, linked to parent `order_id` | **{len(refunded):,}** |
| `CANCELLED` orders | — | Isolated in `orders_cancelled.csv` | **{len(cancelled):,}** |

**Row conservation check:** `{len(delivered):,} + {len(refunded):,} + {len(cancelled):,} + {test_removed:,} + {dups_removed_total:,} = {raw_rows:,}`

## Key Anomaly Notes

1. **Duplicate breakdown by status (total {dups_removed_total:,} removed):** `{dups_removed_by_status}`
   - Test rows removed after dedup: `{test_removed_by_status}` (note: dropping `is_test` *before* dedup removes {raw_test_rows:,} test rows and {dups_removed_total - dups_removed_test:,} non-test duplicates — identical sum of {raw_test_rows + (dups_removed_total - dups_removed_test):,} rows and identical clean totals).
2. **UTC → IST validation:** Max hourly share gap between `app` and `legacy_pos` dropped from **{max_diff_before:.2f} pp** before conversion to **{max_diff_after:.2f} pp** after converting `legacy_pos` UTC timestamps to IST.
3. **Refund timestamp shift (+{lag_hours.min():.1f} hrs min / +{lag_hours.max():.1f} hrs max):**
   - If refunds were grouped by their *own* timestamp instead of their parent `DELIVERED` order's timestamp:
     - **{misplaced_night_to_day:,}** night-order refunds would be misclassified as day.
     - **{misplaced_day_to_night:,}** evening day-order refunds would be misclassified as night.
     - **{misplaced_pre_to_post:,}** pre-launch order refunds would leak into post-launch.
   - `orders_refunded.csv` inherits `is_night`, `is_post_launch`, and `parent_order_date_ist` directly from the parent `DELIVERED` order.
4. **Referential integrity & date coverage:**
   - 0 unknown customers, stores, or riders; 0 city mismatches across `stores.csv`, `riders.csv`, and `customers.csv`.
   - `DELIVERED` IST range: `{delivered['created_at_ist'].min()}` to `{delivered['created_at_ist'].max()}`.
   - Night delivered orders (`00:00–03:59` IST, all post-launch): **{(delivered['is_post_launch'] & delivered['is_night']).sum():,}** across `{delivered.loc[delivered['is_night'], 'order_date_ist'].nunique()}` nights.
   - Day delivered orders post-launch: **{(delivered['is_post_launch'] & ~delivered['is_night']).sum():,}**.
"""
    LOG_PATH.write_text(log_text, encoding="utf-8")

    print("Cleaning completed — all assertions passed!")
    print(f"Raw rows: {raw_rows:,}")
    print(f"Duplicates removed (Q10): {dups_removed_total:,} ({raw_exact_dups:,} exact + {dups_removed_format_shifted:,} format-shifted)")
    print(f"Raw UTC rows (Q11): {raw_utc_rows:,} | max hourly diff app vs legacy_pos: {max_diff_before:.2f} pp -> {max_diff_after:.2f} pp")
    print(f"Test rows removed after dedup: {test_removed:,} (raw: {raw_test_rows:,})")
    print(f"Clean split -> DELIVERED: {len(delivered):,} | REFUNDED: {len(refunded):,} | CANCELLED: {len(cancelled):,}")
    print(f"Saved processed CSVs to {PROCESSED_DIR} and audit log to {LOG_PATH}")


if __name__ == "__main__":
    main()
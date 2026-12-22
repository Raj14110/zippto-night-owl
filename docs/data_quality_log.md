# M1 Data Quality & Cleaning Log

## Before vs. After Summary (`orders.csv`, v1.1)

| Metric / Issue | Before Cleaning | Action Taken | After Cleaning |
| --- | ---: | --- | ---: |
| Total raw rows | 340,249 | Standardize, deduplicate, remove test rows, split by status | 335,647 (active clean rows) |
| Unique `order_id`s | 336,547 | — | 335,647 (unique) |
| Exact duplicate rows | 1,133 | Removed after city/IST standardization | 0 |
| Format-shifted duplicate `order_id` rows | 2,569 | Collapsed after stripping/mapping city & converting UTC→IST | 0 |
| **Total duplicate rows removed (Q10)** | **3,702** | Kept `app` copy preferentially over `legacy_pos` | **0** |
| Raw rows stamped in UTC (`legacy_pos`, `Z`) **(Q11)** | **102,224** | Converted UTC → IST (+05:30; no DST) | 0 (all in IST) |
| City name variants | 13 | `.str.strip().str.lower().map(CITY_MAP)` | 4 canonical cities |
| QA/test rows (`is_test == True`) | 917 raw (900 unique) | Excluded (17 duplicate test rows removed in dedup) | 0 |
| `DELIVERED` orders (clean) | — | Kept in `orders_delivered.csv` | **316,981** |
| `REFUNDED` rows (negative GMV, `-R` suffix) | — | Kept separately in `orders_refunded.csv`, linked to parent `order_id` | **10,005** |
| `CANCELLED` orders | — | Isolated in `orders_cancelled.csv` | **8,661** |

**Row conservation check:** `316,981 + 10,005 + 8,661 + 900 + 3,702 = 340,249`

## Key Anomaly Notes

1. **Duplicate breakdown by status (total 3,702 removed):** `{'DELIVERED': 3477, 'REFUNDED': 123, 'CANCELLED': 102}`
   - Test rows removed after dedup: `{'DELIVERED': 870, 'CANCELLED': 30}` (note: dropping `is_test` *before* dedup removes 917 test rows and 3,685 non-test duplicates — identical sum of 4,602 rows and identical clean totals).
2. **UTC → IST validation:** Max hourly share gap between `app` and `legacy_pos` dropped from **5.73 pp** before conversion to **0.28 pp** after converting `legacy_pos` UTC timestamps to IST.
3. **Refund timestamp shift (+6.0 hrs min / +6.0 hrs max):**
   - If refunds were grouped by their *own* timestamp instead of their parent `DELIVERED` order's timestamp:
     - **1,357** night-order refunds would be misclassified as day.
     - **2,946** evening day-order refunds would be misclassified as night.
     - **33** pre-launch order refunds would leak into post-launch.
   - `orders_refunded.csv` inherits `is_night`, `is_post_launch`, and `parent_order_date_ist` directly from the parent `DELIVERED` order.
4. **Referential integrity & date coverage:**
   - 0 unknown customers, stores, or riders; 0 city mismatches across `stores.csv`, `riders.csv`, and `customers.csv`.
   - `DELIVERED` IST range: `2026-08-03 06:00:31` to `2026-11-22 23:59:33`.
   - Night delivered orders (`00:00–03:59` IST, all post-launch): **29,343** across `56` nights.
   - Day delivered orders post-launch: **144,383**.

# M3 — Answers to the 12 Business Questions (Zippto Night Owl)

**Definitions & Scope**
- **Cleaned data:** `DELIVERED` orders only (`316,981` rows), duplicates & `is_test == True` rows removed, 13 city spellings mapped to 4 canonical cities, all timestamps converted to IST. Refunds (`orders_refunded.csv`) are joined via `parent_order_id` onto the original delivered order's hour and date.
- **Night vs. Day:** `Night` = `00:00–03:59 IST` (`04:00–05:59 IST` has zero orders); `Day` = all other hours (`06:00–23:59 IST`).
- **Since launch:** `2026-09-28` through `2026-11-22` IST (`56` days / 8 weeks; `173,726` delivered orders). Full 16-week span is `2026-08-03` through `2026-11-22` IST.
- **Costs (`cost_sheet.json`, `cost_rider_by_hour.csv`):** 22% margin on `(net_gmv - discount)` + `delivery_fee`, `₹7`/order packaging, hourly rider cost (`₹58` night, `₹34` day, `₹42` late evening), and `₹2,300`/night-enabled store-night (`896` store-nights, `0` zero-order nights).
- **Reproducible sources:** `src/business_questions.py`, `sql/m3_queries.sql`, `src/run_sql.py` (DuckDB verified 12/12), and `src/experiment_analysis.py` (M4 tests for Q12).

| Q | Question | Headline Answer | Notes / Scope |
| --- | --- | --- | --- |
| **Q1** | Delivered orders after cleaning (all 16 weeks) | **316,981** | Verified in row conservation: `316,981 + 10,005 + 8,661 + 900 + 3,702 = 340,249` |
| **Q2** | Net GMV by city since launch (ranked) | 1. **Bengaluru** `₹32,123,771.74`<br>2. **Mumbai** `₹29,164,027.49`<br>3. **Gurugram** `₹17,017,372.66`<br>4. **Hyderabad** `₹16,815,852.52` | Total post-launch: `₹95,121,024.41` net GMV (`₹97,003,805.44` GMV less `₹1,882,781.03` refunds) |
| **Q3** | Night order share since launch | **16.89%** | `29,343` night / `173,726` post-launch delivered orders |
| **Q4** | Average order value (GMV), Night vs. Day | **Night: ₹475.08** \| **Day: ₹575.30** | Night baskets average `₹100.22` smaller than day (`06–23`) |
| **Q5** | On-time % (delivered ≤ promised), Night vs. Day | **Night: 80.31%** \| **Day: 66.58%** | `+13.73 pp` better at night across all 4 cities (Night `79.92%–80.73%`, Day `66.20%–66.81%`) |
| **Q6** | CM per order since launch (incl. 0-order store-nights) | **Night: −₹24.36** \| **Day: +₹94.88** | Night is `+₹45.87` before fixed minus `₹70.23` fixed alloc (`₹2,060,800 / 29,343`); `896/896` active store-nights (`0` zero-order) |
| **Q7** | City with most negative CM per night order | **Hyderabad (`−₹54.67/order`)** | Gurugram is close per order (`−₹53.49/order`) and slightly higher in total loss (`−₹280,221.90` vs. Hyderabad `−₹276,700.42`) |
| **Q8** | Night repeat rate (≥2 orders among night buyers) | **85.72%** | `7,687 / 8,968` active night customers; mean `3.27`, median `3.0` orders |
| **Q9** | Refund rate (`|refund_gmv| / gmv`), Night vs. Day | **Night: 2.72%** \| **Day: 1.81%** | Order-count refund rate: Night `4.62%` vs. Day `2.99%` (~`1.5×` higher at night) |
| **Q10** | Duplicate order rows removed | **3,702** | `1,133` exact + `2,569` format-shifted `order_id` duplicates (`DELIVERED: 3,477`, `REFUNDED: 123`, `CANCELLED: 102`) |
| **Q11** | Raw rows stamped in UTC | **102,224** | `legacy_pos` `Z` timestamps; max hourly share gap vs. `app` fell `5.73 pp → 0.28 pp` after conversion (`94,603` in clean delivered) |
| **Q12** | Experiment: night orders/assigned user & % lift | **free_delivery: 0.7467** vs. **control: 0.6501** (**+14.85%** / `+0.0966`) | `15,754 / 21,098` vs. `13,589 / 20,902` (`0` unassigned); 95% CI `[+0.0670, +0.1262]`, Welch `p < 0.001`, Mann–Whitney `p = 0.0160`. Not profitable: `night_cm_before_fixed/user` fell `−₹12.73` (`−33.13%`, 95% CI `[−₹14.35, −₹11.12]`, `p < 0.001`), and weekly lift decayed from `+36.57%` (Wk 9) to `−0.03%` (Wk 16) |

## City Breakdown for Q7 (Night `00:00–03:59 IST`, Post-Launch)

| City | Night Orders | CM Before Fixed | Fixed Alloc / Order | CM / Order | Total Night CM | Orders / Store-Night | Break-Even / Store-Night |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Hyderabad | 5,061 | ₹47.12 | ₹101.80 | **−₹54.67** | −₹276,700.42 | 22.59 | 48.81 |
| Gurugram | 5,239 | ₹44.85 | ₹98.34 | **−₹53.49** | −₹280,221.90 | 23.39 | 51.28 |
| Mumbai | 8,973 | ₹45.08 | ₹57.42 | **−₹12.34** | −₹110,717.87 | 40.06 | 51.02 |
| Bengaluru | 10,070 | ₹46.47 | ₹51.16 | **−₹4.69** | −₹47,252.86 | 44.96 | 49.49 |

## Key Caveats
- **Q10 cleaning order:** Removing `is_test == True` before deduplication removes `917` test rows and `3,685` non-test duplicates (`4,602` total excluded — identical clean dataset).
- **Refund treatment:** Revenue uses the 22% margin reversal on refunded GMV per `cost_sheet.json`. Across the saved dataset, `276` refunded orders (`13` full, `263` partial) have `net_gmv - discount < 0`.
- **Closed window (`04:00–05:59 IST`):** Rider rate lookup includes hours `4` and `5`, but zero orders occur in that window.
- **Store-level check (blended 50/50 mix):** All `16` night-enabled stores are individually margin-negative at night under the blended 50/50 experiment mix (closest: `SBEN01` at `−₹2.61/order`, `46.2` vs. `48.8` break-even).
- **Subsidy mix in Q6/Q7:** Blended night margins reflect a 50/50 split between `control` (`₹25` delivery fee) and `free_delivery` (`₹0` fee). Projecting 100% `control` (`₹25` fee) rates across all `42,000` assigned users (assuming constant unit economics and no decay) improves total 8-week night CM from `−₹7.15 lakh` to `~−₹4.46 lakh`, with Bengaluru turning profitable (`~+₹46.6k`) and Mumbai narrowing to `~−₹30.5k`, while Gurugram (`~−₹2.41 lakh`) and Hyderabad (`~−₹2.21 lakh`) remain heavily negative.
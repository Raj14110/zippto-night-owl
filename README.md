# Zippto Night Owl — Unit Economics & A/B Experiment

End-to-end profitability and experimentation audit of Zippto's late-night dark-store window (`00:00–03:59 IST`), covering 16 weeks of cleaned delivery data (`3 Aug–22 Nov 2026 IST`; Night Owl launched `28 Sep 2026`) and an 8-week free-delivery A/B test across `42,000` assigned users.

## Live Links
- **GitHub Repository:** https://github.com/Raj14110/zippto-night-owl
- **Streamlit Dashboard:** https://zippto-night-owl-analysis24.streamlit.app/
- **CFO Memo & Report:** https://docs.google.com/document/d/1nM7zMDdHRPwZz44dFuN0GIRtqlbZT8OfIAQx1n80DCY/edit?usp=sharing

## Executive Findings
- **Headline verdict:** Turn **off** free night delivery. The `₹0` delivery-fee treatment lifted night orders per assigned user by **`+14.85%`** (`0.7467` vs. `0.6501`, 95% CI `[+0.0670, +0.1262]`, Welch `p < 0.001`), but reduced `night_cm_before_fixed` by **`−₹12.73/user`** (`−33.13%`, `p < 0.001`) and decayed from **`+36.57%` (Wk 9)** to **`−0.03%` (Wk 16)**.
- **Blended 50/50 night economics look worse than baseline:** Under the actual 50/50 split, all 4 cities and all 16 stores appear margin-negative (`−₹24.36/order`, `−₹7.15 lakh` total night CM vs. Day `+₹94.88/order`).
- **Counterfactual at 100% Control (`₹25` night fee, constant unit economics):** Projecting arm-level rates onto all `42,000` users recovers `~₹2.69 lakh` vs. the 50/50 split (and avoids `~₹5.35 lakh` in extra losses vs. 100% free delivery), flipping **Bengaluru profitable (`~+₹46.6k`)**, narrowing **Mumbai to `~−₹30.5k`** (`~2.3` orders/store-night short of break-even), while **Gurugram (`~−₹2.41 lakh`)** and **Hyderabad (`~−₹2.21 lakh`)** remain deeply negative.

## Repository Structure
- `app.py` — Streamlit + Plotly dashboard reading only the 8 lightweight CSVs in `data/app/` with `@st.cache_data` (4 tabs, interactive rollout counterfactual slider).
- `requirements-analysis.txt` —  dependencies for the whole project except the dependencies for the app (`numpy`, `pandas`, `duckdb`,`scipy`,`statsmodels`).

- `src/clean_data.py` — Deduplication, test-row filtering, city canonicalization, UTC→IST conversion, and refund parent join.
- `src/diagnose_anomalies.py` — Data quality diagnostic checks (duplicates, UTC offset, refund linkage).
- `src/unit_economics.py` — Per-order revenue, 22% margin reversal, rider/packaging costs, and `₹2,300`/store-night fixed allocation across `896` active store-nights.
- `src/business_questions.py` — Python computation of Q1–Q12 and export of 5 dashboard CSVs.
- `sql/m3_queries.sql` — SQL equivalents for Q1–Q12.
- `src/run_sql.py` — DuckDB runner verifying `sql/m3_queries.sql` matches `business_questions.py` (`12/12`).
- `src/experiment_analysis.py` — SRM, treatment integrity, covariate balance, Welch/z/Mann–Whitney tests, customer-clustered OLS guardrails, BH-FDR city slices, weekly decay, MDE, and export of 3 dashboard CSVs.
- `data/app/` — 8 committed pre-aggregated CSVs powering Streamlit Cloud (`≤ 0.02 MB` each).
- `docs/m3_answers.md` — Full Q1–Q12 table and caveats.

## How to Reproduce
Raw (`data/raw/`) and row-level processed (`data/processed/`) CSVs are excluded via `.gitignore` due to size (`orders.csv`: `35.21 MB`, `orders_unit_economics.csv`: `77.46 MB`).

With the raw dataset placed under `data/raw/`:
1. `python src/clean_data.py`
2. `python src/unit_economics.py`
3. `python src/business_questions.py`
4. `python src/run_sql.py` (DuckDB SQL check — requires `duckdb`)
5. `python src/experiment_analysis.py` (requires `scipy`, `statsmodels`)
6. `streamlit run app.py` (runs standalone using committed `data/app/` CSVs)

## Key Data & Modeling Caveats
- **Duplicate orders (Q10):** `3,702` duplicate `order_id` rows removed (`1,133` exact + `2,569` format-shifted). Dropping `is_test == True` before deduplication removes `917` test rows and `3,685` non-test duplicates (`4,602` total excluded — identical clean output).
- **Timezone fix (Q11):** `102,224` raw `legacy_pos` rows stamped in UTC converted to IST (`94,603` in clean delivered orders), shrinking max hourly share gap vs. `app` from `5.73 pp` to `0.28 pp`.
- **Refund linkage & margin reversal:** Refunds (`10,005` rows) join via `parent_order_id` onto the original delivered order's date/hour. Revenue reverses `22%` on refunded GMV; `276` refunded orders (`13` full, `263` partial) have `net_gmv - discount < 0`.
- **Closed window (`04:00–05:59 IST`):** Rider rate lookup includes hours 4 and 5, but zero orders occur in that window.
- **Experiment checks:** Night `delivery_fee` is deterministically `₹0` (treatment) vs. `₹25` (control). `signup_days_before_launch` differed by `−2.95` days (`p = 0.0088`, ~1.1% tenure gap); behavioral pre-launch metrics were balanced (`p > 0.39`). Counterfactual projections assume constant unit economics and ignore Week 16 novelty decay (meaning 100% free delivery could perform worse than projected).

## M7 — AI Judgment (Where AI Helped, How I Checked It, Where It Was Wrong)

- **Where AI helped:** Scaffolding the cleaning and unit-economics scripts (`src/clean_data.py`, `src/unit_economics.py`), drafting DuckDB-equivalent SQL (`sql/m3_queries.sql`) from pandas logic, structuring statistical tests (`src/experiment_analysis.py`: SRM, Welch/Mann–Whitney, customer-clustered OLS, BH-FDR), building the Streamlit + Plotly dashboard (`app.py`), and drafting the CFO memo & `README.md`.
- **How I verified AI output:**
  - **Row conservation & order invariance:** Confirmed `316,981 + 10,005 + 8,661 + 900 + 3,702 = 340,249` raw rows and verified dropping `is_test` before vs. after deduplication yields the identical clean dataset (`917` test + `3,685` non-test duplicates).
  - **Independent SQL vs. Python reconciliation:** Executed all 12 queries in `sql/m3_queries.sql` via DuckDB (`src/run_sql.py`) and matched `src/business_questions.py` **12/12** down to the rounded decimal.
  - **Timezone & experiment audits:** Verified UTC→IST cut the max hourly share gap (`legacy_pos` vs. `app`) from `5.73 pp` to `0.28 pp`, checked SRM (`p = 0.3389`), deterministic fee separation (`₹0` vs. `₹25`), and pre-launch balance (`p > 0.39`).
  - **Live-link verification:** Tested the deployed Streamlit URL, GitHub API creation timestamp, and view-only CFO memo in Incognito.
- **Where AI was wrong (caught by checking the data directly):**
  1. **Headline catch — `277` vs. `276` negative `(net_gmv − discount)` rows:** An earlier summary reported `277` orders where `(net_gmv − discount) < 0`. Re-querying the saved `data/processed/orders_unit_economics.csv` returned **`276`** (`13` full, `263` partial). Inspecting boundary row `O0008208` (`gmv = 421.56`, `refund_gmv = −358.33`, `net_gmv = 63.23`, `discount = 63.23`) showed IEEE-754 floating-point dust (`+2.13e-14`) sitting on zero — small in rupee terms, but a concrete reminder not to trust summary counts without re-checking the persisted output.
  2. **Secondary catches:** Re-checking the counterfactual math corrected the CFO memo's 4-week run-rate relief to **`~₹1.34 lakh`** vs. the 50/50 split (`₹268,664 / 2`) and **`~₹2.67 lakh`** vs. 100% free delivery (`₹534,832 / 2`). On deployment, Streamlit Cloud skipped the singular `requirement.txt` (`ModuleNotFoundError: plotly`), caught via `git ls-files` and fixed by renaming to `requirements.txt`.
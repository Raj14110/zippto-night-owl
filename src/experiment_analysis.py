from pathlib import Path
import numpy as np
import pandas as pd
from scipy import stats
import statsmodels.api as sm
from statsmodels.stats.proportion import proportions_ztest
from statsmodels.stats.multitest import multipletests
from statsmodels.stats.power import TTestIndPower


OUT_PATH = Path("docs/experiment_analysis.txt")
lines = []
def log(*args, sep=" "):
    text = sep.join(str(a) for a in args)
    print(text)
    lines.append(text)

ROOT = Path(__file__).resolve().parent.parent
ORDERS_PATH = ROOT / "data" / "processed" / "orders_unit_economics.csv"
EA_PATH = ROOT / "data" / "raw" / "experiment_assignment.csv"
CUST_PATH = ROOT / "data" / "raw" / "customers.csv"


APP_DIR = ROOT / "data" / "app"
APP_DIR.mkdir(parents=True, exist_ok=True)

START_DATE = pd.Timestamp("2026-08-03")


def welch_diff_ci(treat, ctrl, alpha=0.05):
    t_vals = np.asarray(treat, dtype=float)
    c_vals = np.asarray(ctrl, dtype=float)
    n1, n0 = len(t_vals), len(c_vals)
    m1, m0 = t_vals.mean(), c_vals.mean()
    v1, v0 = t_vals.var(ddof=1), c_vals.var(ddof=1)
    diff = m1 - m0
    se = np.sqrt(v1 / n1 + v0 / n0)
    df_w = (v1 / n1 + v0 / n0) ** 2 / (
        (v1 / n1) ** 2 / (n1 - 1) + (v0 / n0) ** 2 / (n0 - 1)
    )
    _, p_val = stats.ttest_ind(t_vals, c_vals, equal_var=False)
    t_crit = stats.t.ppf(1 - alpha / 2, df_w)
    return m1, m0, diff, se, diff - t_crit * se, diff + t_crit * se, p_val


def prop_diff_ci(c1, n1, c0, n0, alpha=0.05):
    p1, p0 = c1 / n1, c0 / n0
    diff = p1 - p0
    se = np.sqrt(p1 * (1 - p1) / n1 + p0 * (1 - p0) / n0)
    z_crit = stats.norm.ppf(1 - alpha / 2)
    _, p_val = proportions_ztest([c1, c0], [n1, n0], alternative="two-sided")
    return p1, p0, diff, se, diff - z_crit * se, diff + z_crit * se, p_val


def clustered_ols(data, col, group_col="is_treat", cluster_col="customer_id", alpha=0.05):
    sub = data[[col, group_col, cluster_col]].dropna().copy()
    y = sub[col].astype(float)
    X = sm.add_constant(sub[group_col].astype(float))
    naive = sm.OLS(y, X).fit()
    cl = sm.OLS(y, X).fit(cov_type="cluster", cov_kwds={"groups": sub[cluster_col]})
    coef = float(cl.params.iloc[1])
    se_cl = float(cl.bse.iloc[1])
    se_naive = float(naive.bse.iloc[1])
    p_val = float(cl.pvalues.iloc[1])
    ci_low, ci_high = [float(x) for x in cl.conf_int(alpha=alpha).iloc[1]]
    m0 = float(sub.loc[sub[group_col] == 0, col].mean())
    m1 = float(sub.loc[sub[group_col] == 1, col].mean())
    return m1, m0, coef, se_cl, se_naive, ci_low, ci_high, p_val


# Load & sanitize strings
ea_raw = pd.read_csv(EA_PATH, dtype=str)
ws_issues = {c: int((ea_raw[c] != ea_raw[c].str.strip()).sum()) for c in ea_raw.columns}
ea = ea_raw.copy()
for c in ["customer_id", "experiment_group", "assigned_at"]:
    ea[c] = ea[c].str.strip()

assert ea["customer_id"].is_unique, "Duplicate customer_id in experiment_assignment.csv"
assert set(ea["experiment_group"].unique()) == {"control", "free_delivery"}, "Unexpected experiment_group values"

customers = pd.read_csv(CUST_PATH, dtype={"customer_id": str, "city": str, "signup_date": str})
customers["customer_id"] = customers["customer_id"].str.strip()
customers["city"] = customers["city"].str.strip()
ea = ea.merge(customers[["customer_id", "city", "signup_date"]], on="customer_id", how="left", validate="one_to_one")
assert ea["city"].notna().all(), "Missing city for assigned customers"

orders = pd.read_csv(ORDERS_PATH, dtype={"order_id": str, "customer_id": str, "store_id": str})
orders["customer_id"] = orders["customer_id"].str.strip()
orders["is_night"] = orders["is_night"].astype(bool)
orders["is_post_launch"] = orders["is_post_launch"].astype(bool)
orders["is_on_time"] = orders["is_on_time"].astype(bool)
orders["has_refund"] = (orders["refund_gmv"] < 0).astype(int)
orders["order_week"] = ((pd.to_datetime(orders["order_date_ist"]) - START_DATE).dt.days // 7) + 1

ord_ea = orders.merge(ea[["customer_id", "experiment_group"]], on="customer_id", how="inner", validate="many_to_one")
ord_ea["is_treat"] = (ord_ea["experiment_group"] == "free_delivery").astype(int)

# -------------------------------------------------------------------------
# 1. Assignment Audit & SRM Check
# -------------------------------------------------------------------------
log("=" * 72)
log("1. ASSIGNMENT AUDIT & SRM CHECK")
log("=" * 72)
log("Whitespace fixes in experiment_assignment.csv:", ws_issues)
log("Unique assigned_at after strip:", ea["assigned_at"].unique().tolist())

n_treat = int((ea["experiment_group"] == "free_delivery").sum())
n_ctrl = int((ea["experiment_group"] == "control").sum())
n_tot = len(ea)
chi2_srm, p_srm = stats.chisquare([n_treat, n_ctrl], f_exp=[n_tot / 2, n_tot / 2])
log(
    f"Groups: free_delivery={n_treat:,} ({n_treat/n_tot*100:.2f}%), "
    f"control={n_ctrl:,} ({n_ctrl/n_tot*100:.2f}%)"
)
log(f"SRM chi2={chi2_srm:.4f}, p={p_srm:.4f} -> {'PASS (no SRM)' if p_srm >= 0.01 else 'FAIL (investigate SRM)'}")
unassigned_post = int((~orders.loc[orders["is_post_launch"], "customer_id"].isin(ea["customer_id"])).sum())
log(f"Post-launch delivered orders from unassigned customers: {unassigned_post:,}")

# -------------------------------------------------------------------------
# 2. Treatment Integrity (delivery fee & promo check)
# -------------------------------------------------------------------------
log("\n" + "=" * 72)
log("2. TREATMENT INTEGRITY (DELIVERY FEE & PROMO CHECK)")
log("=" * 72)
integrity = (
    ord_ea.assign(period=np.where(ord_ea["is_post_launch"], "Post", "Pre"),
                  band=np.where(ord_ea["is_night"], "Night", "Day"))
    .groupby(["period", "band", "experiment_group"], as_index=False)
    .agg(
        orders=("order_id", "count"),
        mean_fee=("delivery_fee", "mean"),
        pct_zero_fee=("delivery_fee", lambda s: (s == 0).mean() * 100),
        mean_discount=("discount", "mean"),
        pct_promo=("promo_code", lambda s: s.notna().mean() * 100),
    )
)
log(integrity.round(2).to_string(index=False))

# -------------------------------------------------------------------------
# 3. Customer-Level Table (ALL 42,000 assigned users — zero-order kept!)
# -------------------------------------------------------------------------
def agg_user(sub, prefix):
    return (
        sub.groupby("customer_id", as_index=False)
        .agg(
            **{
                f"{prefix}_orders": ("order_id", "count"),
                f"{prefix}_gmv": ("gmv", "sum"),
                f"{prefix}_net_gmv": ("net_gmv", "sum"),
                f"{prefix}_cm_bf": ("cm_before_fixed", "sum"),
            }
        )
    )

pre_all = ord_ea.loc[~ord_ea["is_post_launch"]]# all pre launch orders
post_night = ord_ea.loc[ord_ea["is_post_launch"] & ord_ea["is_night"]] # post launch night orders
post_day = ord_ea.loc[ord_ea["is_post_launch"] & ~ord_ea["is_night"]]# post launch day orders
post_all = ord_ea.loc[ord_ea["is_post_launch"]]# all post launch orders

users = ea.copy()
for sub, pfx in [(pre_all, "pre"), (post_night, "night"), (post_day, "day"), (post_all, "total")]:
    users = users.merge(agg_user(sub, pfx), on="customer_id", how="left", validate="one_to_one")
num_cols = [c for c in users.columns if c.endswith(("_orders", "_gmv", "_cm_bf"))]
users[num_cols] = users[num_cols].fillna(0.0)
users["activated_night"] = (users["night_orders"] >= 1).astype(int)
users["repeat_night_all"] = (users["night_orders"] >= 2).astype(int)
users["signup_days_before_launch"] = (pd.Timestamp("2026-09-28") - pd.to_datetime(users["signup_date"])).dt.days

log("\n USERS TABLE SAMPLE-------\n")
log(users.sample(n=5,random_state=32).round(2).to_string(index=False))
log("\n ---------------------------------------------------------------\n")
# Balance check
log("\n" + "=" * 72)
log("3. PRE-LAUNCH BALANCE CHECK (ALL 42,000 USERS)")
log("=" * 72)
ut = users.loc[users["experiment_group"] == "free_delivery"]
uc = users.loc[users["experiment_group"] == "control"]
for col in ["pre_orders", "pre_gmv", "pre_cm_bf", "signup_days_before_launch"]:
    m1, m0, diff, _, lo, hi, p = welch_diff_ci(ut[col], uc[col])
    log(f"  {col:28s}: treat={m1:8.3f} | ctrl={m0:8.3f} | diff={diff:+8.3f} | p={p:.4f}")
ct_city = pd.crosstab(users["city"], users["experiment_group"])
chi2_city, p_city, _, _ = stats.chi2_contingency(ct_city)
log(f"  {'city_mix (chi2)':28s}: chi2={chi2_city:.4f}, p={p_city:.4f}")

# -------------------------------------------------------------------------
# 4. Primary & Secondary Customer-Level Tests (Unit of Randomization)
# -------------------------------------------------------------------------
log("\n" + "=" * 72)
log("4. CUSTOMER-LEVEL RESULTS (ALL 42,000 ASSIGNED USERS)")
log("=" * 72)
summary_rows = []

def record_welch(metric_name, level, t_s, c_s, note=""):
    m1, m0, diff, se, lo, hi, p = welch_diff_ci(t_s, c_s)
    rel = (m1 / m0 - 1) * 100 if abs(m0) > 1e-9 else np.nan
    summary_rows.append({
        "level": level, "metric": metric_name, "treat_mean": m1, "ctrl_mean": m0,
        "abs_lift": diff, "rel_lift_pct": rel, "ci_low": lo, "ci_high": hi,
        "se": se, "p_value": p, "note": note,
    })

def record_prop(metric_name, level, c1, n1, c0, n0, note=""):
    p1, p0, diff, se, lo, hi, p = prop_diff_ci(c1, n1, c0, n0)
    rel = (p1 / p0 - 1) * 100 if abs(p0) > 1e-9 else np.nan
    summary_rows.append({
        "level": level, "metric": metric_name, "treat_mean": p1, "ctrl_mean": p0,
        "abs_lift": diff, "rel_lift_pct": rel, "ci_low": lo, "ci_high": hi,
        "se": se, "p_value": p, "note": note,
    })

record_welch("night_orders_per_user", "customer", ut["night_orders"], uc["night_orders"], "Q12 primary")
record_prop("activated_night_rate", "customer", int(ut["activated_night"].sum()), len(ut), int(uc["activated_night"].sum()), len(uc), ">=1 night order")
record_prop("repeat_night_all_assigned", "customer", int(ut["repeat_night_all"].sum()), len(ut), int(uc["repeat_night_all"].sum()), len(uc), ">=2 night orders (ITT)")
record_welch("day_orders_per_user", "customer", ut["day_orders"], uc["day_orders"], "Cannibalization check")
record_welch("total_orders_per_user", "customer", ut["total_orders"], uc["total_orders"], "Night + Day combined")
record_welch("night_net_gmv_per_user", "customer", ut["night_net_gmv"], uc["night_net_gmv"], "Post-launch night")
record_welch("night_cm_before_fixed_per_user", "customer", ut["night_cm_bf"], uc["night_cm_bf"], "Profitability before fixed")
record_welch("total_cm_before_fixed_per_user", "customer", ut["total_cm_bf"], uc["total_cm_bf"], "All-day CM before fixed")

# Mann-Whitney robustness check on Q12
u_stat, p_mwu = stats.mannwhitneyu(ut["night_orders"], uc["night_orders"], alternative="two-sided")
log(f"Mann-Whitney robustness (night_orders_per_user): U={u_stat:,.0f}, p={p_mwu:.4e}")

# Conditional repeat rate (caution: post-treatment selection!)
ut_act = ut.loc[ut["activated_night"] == 1]
uc_act = uc.loc[uc["activated_night"] == 1]
record_prop(
    "repeat_night_conditional", "customer_conditional",
    int((ut_act["night_orders"] >= 2).sum()), len(ut_act),
    int((uc_act["night_orders"] >= 2).sum()), len(uc_act),
    "Conditional on >=1 night order (selection caveat)"
)

# -------------------------------------------------------------------------
# 5. Order-Level Night Guardrails (Clustered SEs by customer_id!)
# -------------------------------------------------------------------------
log("\n" + "=" * 72)
log("5. ORDER-LEVEL NIGHT GUARDRAILS (CUSTOMER-CLUSTERED SEs)")
log("=" * 72)
for col, note in [
    ("gmv", "AOV"),
    ("delivery_fee", "Treatment fee drop"),
    ("discount", "Discount guardrail"),
    ("net_revenue", "Net rev per order"),
    ("cm_before_fixed", "CM before fixed / order"),
    ("is_on_time", "SLA guardrail"),
    ("has_refund", "Any-refund order rate"),
]:
    m1, m0, coef, se_cl, se_naive, lo, hi, p = clustered_ols(post_night, col)
    rel = (m1 / m0 - 1) * 100 if abs(m0) > 1e-9 else np.nan
    summary_rows.append({
        "level": "order_clustered", "metric": col, "treat_mean": m1, "ctrl_mean": m0,
        "abs_lift": coef, "rel_lift_pct": rel, "ci_low": lo, "ci_high": hi,
        "se": se_cl, "p_value": p, "note": f"{note} (naive_se={se_naive:.4f})",
    })
    log(f"  {col:18s}: cl_se={se_cl:.4f} vs naive_se={se_naive:.4f} (ratio={se_cl/se_naive:.2f}x)")

exp_summary = pd.DataFrame(summary_rows)
log("\n=== Full Experiment Summary Table ===")
log(
    exp_summary[["level", "metric", "treat_mean", "ctrl_mean", "abs_lift", "rel_lift_pct", "ci_low", "ci_high", "p_value"]]
    .round(4).to_string(index=False)
)

# -------------------------------------------------------------------------
# 6. City Breakdown (BH-FDR corrected across 4 cities)
# -------------------------------------------------------------------------
city_rows = []
for city in sorted(users["city"].unique()):
    sub = users.loc[users["city"] == city]
    st = sub.loc[sub["experiment_group"] == "free_delivery"]
    sc = sub.loc[sub["experiment_group"] == "control"]
    m1, m0, diff, se, lo, hi, p = welch_diff_ci(st["night_orders"], sc["night_orders"])
    cm1, cm0, cm_diff, _, cm_lo, cm_hi, cm_p = welch_diff_ci(st["night_cm_bf"], sc["night_cm_bf"])
    city_rows.append({
        "city": city, "n_treat": len(st), "n_ctrl": len(sc),
        "treat_orders_per_user": m1, "ctrl_orders_per_user": m0,
        "abs_lift": diff, "rel_lift_pct": (m1 / m0 - 1) * 100,
        "ci_low": lo, "ci_high": hi, "p_value": p,
        "treat_cm_bf_per_user": cm1, "ctrl_cm_bf_per_user": cm0,
        "cm_bf_diff_per_user": cm_diff, "cm_bf_p_value": cm_p,
    })
city_df = pd.DataFrame(city_rows)
city_df["p_fdr_bh"] = multipletests(city_df["p_value"], method="fdr_bh")[1]
city_df["cm_bf_p_fdr_bh"] = multipletests(city_df["cm_bf_p_value"], method="fdr_bh")[1]
log("\n=== Experiment By City (BH-FDR corrected) ===")
log(city_df.round(4).to_string(index=False))

# -------------------------------------------------------------------------
# 7. Weekly Novelty / Decay Check (Weeks 9-16)
# -------------------------------------------------------------------------
wk_orders = (
    post_night.groupby(["order_week", "experiment_group"], as_index=False)
    .agg(orders=("order_id", "count"), cm_before_fixed=("cm_before_fixed", "mean"), mean_fee=("delivery_fee", "mean"))
)
wk_orders["assigned_users"] = np.where(wk_orders["experiment_group"] == "free_delivery", n_treat, n_ctrl)
wk_orders["orders_per_user"] = wk_orders["orders"] / wk_orders["assigned_users"]
wk_piv = wk_orders.pivot(index="order_week", columns="experiment_group", values="orders_per_user").reset_index()
wk_piv["rel_lift_pct"] = (wk_piv["free_delivery"] / wk_piv["control"] - 1) * 100
log("\n=== Weekly Night Orders per Assigned User (Weeks 9-16) ===")
log(wk_piv.round(4).to_string(index=False))

# -------------------------------------------------------------------------
# 8. Power / MDE Check (80% power, alpha=0.05)
# -------------------------------------------------------------------------
sd_c = float(uc["night_orders"].std(ddof=1))
d_mde = TTestIndPower().solve_power(
    effect_size=None, nobs1=n_ctrl, ratio=n_treat / n_ctrl,
    alpha=0.05, power=0.80, alternative="two-sided",
)
mde_abs = d_mde * sd_c
mde_pct = mde_abs / uc["night_orders"].mean() * 100
log(f"\nMDE (80% power, alpha=0.05): {mde_abs:.4f} night orders/user ({mde_pct:.2f}% relative lift)")

# Export for Streamlit
exp_summary.to_csv(APP_DIR / "experiment_summary.csv", index=False)
city_df.to_csv(APP_DIR / "experiment_by_city.csv", index=False)
wk_piv.to_csv(APP_DIR / "experiment_weekly.csv", index=False)
log(f"\nExported 3 CSVs to: {APP_DIR.relative_to(ROOT)}")


OUT_PATH.write_text("\n".join(lines), encoding="utf-8")
log(f"\n-------------Saved audit report to {OUT_PATH} ---------------")
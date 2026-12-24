from pathlib import Path
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

st.set_page_config(page_title="Zippto Night Owl", layout="wide")

APP_DIR = Path(__file__).resolve().parent / "data" / "app"


def fmt_inr(val: float, decimals: int = 0) -> str:
    sign = "-" if val < 0 else ""
    return f"{sign}₹{abs(val):,.{decimals}f}"


def fmt_p(p: float) -> str:
    return "< 0.001" if p < 0.001 else f"{p:.4f}"


@st.cache_data
def load_data():
    hourly = pd.read_csv(APP_DIR / "hourly_waterfall.csv")
    band_city = pd.read_csv(APP_DIR / "band_city_summary.csv")
    night_store = pd.read_csv(APP_DIR / "night_by_store.csv")
    daily = pd.read_csv(APP_DIR / "daily_trends.csv")
    m3_summary = pd.read_csv(APP_DIR / "m3_summary.csv")
    exp_summary = pd.read_csv(APP_DIR / "experiment_summary.csv")
    exp_city = pd.read_csv(APP_DIR / "experiment_by_city.csv")
    exp_weekly = pd.read_csv(APP_DIR / "experiment_weekly.csv")
    daily["order_date_ist"] = pd.to_datetime(daily["order_date_ist"])
    return hourly, band_city, night_store, daily, m3_summary, exp_summary, exp_city, exp_weekly


(
    hourly,
    band_city,
    night_store,
    daily,
    m3_summary,
    exp_summary,
    exp_city,
    exp_weekly,
) = load_data()

# Top-level KPIs (computed directly from CSVs)
total_delivered_16w = int(daily["orders"].sum())
post_total_orders = int(band_city["orders"].sum())
night_city = band_city.loc[band_city["hour_band"] == "Night (00-03)"].copy()
night_orders = int(night_city["orders"].sum())
night_share = night_orders / post_total_orders * 100
night_total_cm = float(night_city["total_cm"].sum())
night_cm_per_order = night_total_cm / night_orders

st.title("Zippto Night Owl — Unit Economics & A/B Experiment")
st.caption(
    "16 weeks cleaned data (3 Aug–22 Nov 2026 IST; Night Owl launched 28 Sep 2026). "
    "Night = 00:00–03:59 IST · Pre-aggregated from data/app/ CSVs."
)

k1, k2, k3, k4 = st.columns(4)
k1.metric("Delivered Orders (16 wks)", f"{total_delivered_16w:,}")
k2.metric("Post-Launch Night Share", f"{night_share:.2f}%", f"{night_orders:,} / {post_total_orders:,}")
k3.metric("Night CM / Order (blended)", fmt_inr(night_cm_per_order, 2), "vs. Day +₹94.88")
k4.metric("Total Night CM (8 wks)", fmt_inr(night_total_cm), "50/50 subsidy mix")

st.info(
    "**Recommendation headline:** Turn off free night delivery — its +14.85% order lift "
    "lost **₹12.73/user** before fixed costs and faded to **-0.03% by Week 16**. "
    "At the ₹25 control fee, **Bengaluru turns profitable**, Mumbai sits ~2.3 orders/store-night "
    "below break-even, and Gurugram & Hyderabad stay deeply negative."
)

tab1, tab2, tab3, tab4 = st.tabs(
    ["Overview & Unit Economics", "Cities & Stores", "A/B Experiment", "Q1–Q12 & Caveats"]
)

# -------------------------------------------------------------------------
# TAB 1: OVERVIEW & UNIT ECONOMICS
# -------------------------------------------------------------------------
with tab1:
    st.subheader("Night Contribution Margin Waterfall (per Order, Post-Launch Blended)")
    night_hours = hourly.loc[hourly["order_hour_ist"].between(0, 3)]
    w = night_hours["orders"]

    def wavg(col: str) -> float:
        return float((night_hours[col] * w).sum() / w.sum())

    w_net_rev = wavg("net_revenue")
    w_rider = wavg("rider_cost")
    w_pkg = wavg("packaging_cost")
    w_fixed = wavg("night_store_cost_alloc")
    w_total = w_net_rev - w_rider - w_pkg - w_fixed

    fig_wf = go.Figure(
        go.Waterfall(
            orientation="v",
            measure=["relative", "relative", "relative", "relative", "total"],
            x=["Net Revenue", "Rider Cost", "Packaging", "Night Store Fixed", "CM / Order"],
            y=[w_net_rev, -w_rider, -w_pkg, -w_fixed, 0],
            text=[
                fmt_inr(w_net_rev, 2),
                fmt_inr(-w_rider, 2),
                fmt_inr(-w_pkg, 2),
                fmt_inr(-w_fixed, 2),
                fmt_inr(w_total, 2),
            ],
            textposition="outside",
            decreasing={"marker": {"color": "#D9534F"}},
            increasing={"marker": {"color": "#2E8B57"}},
            totals={"marker": {"color": "#333333"}},
        )
    )
    fig_wf.update_layout(height=360, yaxis_title="INR per Night Order", showlegend=False)
    st.plotly_chart(fig_wf)
    st.caption(
        "Net revenue = 22% of (net GMV - discount) + delivery fee. "
        "₹2,300/store-night fixed cost spread over 896 active store-nights (0 zero-order nights)."
    )

    c1, c2 = st.columns(2)

    all_hours = pd.DataFrame({"order_hour_ist": list(range(24))})
    hw_full = all_hours.merge(hourly, on="order_hour_ist", how="left")
    hw_full["orders"] = hw_full["orders"].fillna(0)
    hw_full["period"] = hw_full["order_hour_ist"].apply(
        lambda h: "Night (00–03)" if h <= 3 else ("Closed (04–05)" if h <= 5 else "Day (06–23)")
    )

    with c1:
        st.subheader("Hourly Orders (Post-Launch IST)")
        fig_hr = px.bar(
            hw_full,
            x="order_hour_ist",
            y="orders",
            color="period",
            color_discrete_map={
                "Night (00–03)": "#D9534F",
                "Closed (04–05)": "#BDBDBD",
                "Day (06–23)": "#4C78A8",
            },
            labels={"order_hour_ist": "Hour (IST)", "orders": "Delivered Orders", "period": ""},
        )
        fig_hr.update_xaxes(dtick=1)
        fig_hr.update_layout(height=340, legend_orientation="h", legend_y=1.12)
        st.plotly_chart(fig_hr)
        st.caption("04:00–05:59 IST has zero orders (closed window).")

    with c2:
        st.subheader("CM per Order by Hour (Active Hours)")
        fig_cm_hr = px.line(
            hourly,
            x="order_hour_ist",
            y="cm_per_order",
            markers=True,
            labels={"order_hour_ist": "Hour (IST)", "cm_per_order": "CM / Order (INR)"},
        )
        fig_cm_hr.add_hline(y=0, line_dash="dash", line_color="gray")
        fig_cm_hr.update_xaxes(dtick=1)
        fig_cm_hr.update_layout(height=340)
        st.plotly_chart(fig_cm_hr)

    st.subheader("Daily Orders Across All 16 Weeks (Night vs. Day)")
    fig_daily = px.line(
        daily,
        x="order_date_ist",
        y="orders",
        color="period_band",
        color_discrete_map={"Night (00-03)": "#D9534F", "Day (06-23)": "#4C78A8"},
        labels={"order_date_ist": "Date (IST)", "orders": "Delivered Orders", "period_band": ""},
    )
    fig_daily.add_shape(
        type="line",
        x0="2026-09-28",
        x1="2026-09-28",
        y0=0,
        y1=1,
        yref="paper",
        line={"dash": "dash", "color": "gray"},
    )
    fig_daily.add_annotation(
        x="2026-09-28",
        y=1,
        yref="paper",
        text="Night launch (28 Sep)",
        showarrow=False,
        yanchor="bottom",
    )
    fig_daily.update_layout(height=330, legend_orientation="h", legend_y=1.12)
    st.plotly_chart(fig_daily)

# -------------------------------------------------------------------------
# TAB 2: CITIES & STORES
# -------------------------------------------------------------------------
with tab2:
    st.subheader("City Night Density vs. Break-Even (Post-Launch Blended 50/50 Mix)")
    city_long = night_city.melt(
        id_vars="city",
        value_vars=["orders_per_store_night", "breakeven_orders_per_store_night"],
        var_name="metric",
        value_name="orders_per_sn",
    )
    city_long["metric"] = city_long["metric"].map(
        {
            "orders_per_store_night": "Actual Orders / Store-Night",
            "breakeven_orders_per_store_night": "Break-Even Orders / Store-Night",
        }
    )
    fig_city = px.bar(
        city_long,
        x="city",
        y="orders_per_sn",
        color="metric",
        barmode="group",
        text_auto=".1f",
        color_discrete_map={
            "Actual Orders / Store-Night": "#4C78A8",
            "Break-Even Orders / Store-Night": "#D9534F",
        },
        labels={"city": "City", "orders_per_sn": "Orders / Store-Night", "metric": ""},
    )
    fig_city.update_layout(height=360, legend_orientation="h", legend_y=1.12)
    st.plotly_chart(fig_city)
    st.caption("Gurugram & Hyderabad sit less than halfway to break-even under the blended mix.")

    st.divider()
    city_choice = st.selectbox(
        "Filter stores by city:",
        ["All Cities"] + sorted(night_store["city"].unique().tolist()),
    )
    store_view = night_store.copy()
    if city_choice != "All Cities":
        store_view = store_view.loc[store_view["city"] == city_choice].copy()
    store_view = store_view.sort_values("cm_per_order", ascending=True)

    st.subheader("Night CM per Order by Store")
    fig_store = px.bar(
        store_view,
        x="cm_per_order",
        y="store_id",
        color="city",
        orientation="h",
        text_auto=".2f",
        labels={"cm_per_order": "CM / Order (INR)", "store_id": "Store ID", "city": "City"},
    )
    fig_store.add_vline(x=0, line_dash="dash", line_color="gray")
    fig_store.update_layout(height=max(320, 28 * len(store_view) + 100))
    st.plotly_chart(fig_store)

    st.dataframe(
        store_view[
            [
                "city",
                "store_id",
                "orders",
                "orders_per_store_night",
                "breakeven_orders_per_store_night",
                "cm_before_fixed",
                "fixed_alloc_per_order",
                "cm_per_order",
                "total_cm",
                "on_time_pct",
            ]
        ].round(2),
        hide_index=True,
    )

# -------------------------------------------------------------------------
# TAB 3: A/B EXPERIMENT & COUNTERFACTUAL
# -------------------------------------------------------------------------
with tab3:
    ord_row = exp_summary.loc[exp_summary["metric"] == "night_orders_per_user"].iloc[0]
    cm_row = exp_summary.loc[exp_summary["metric"] == "night_cm_before_fixed_per_user"].iloc[0]
    wk9_lift = float(exp_weekly.loc[exp_weekly["order_week"] == 9, "rel_lift_pct"].iloc[0])
    wk16_lift = float(exp_weekly.loc[exp_weekly["order_week"] == 16, "rel_lift_pct"].iloc[0])

    e1, e2, e3 = st.columns(3)
    e1.metric(
        "Night Orders / User Lift",
        f"{ord_row['rel_lift_pct']:+.2f}%",
        f"{ord_row['abs_lift']:+.4f} orders (p {fmt_p(ord_row['p_value'])})",
    )
    e2.metric(
        "Night CM Before Fixed / User",
        fmt_inr(cm_row["abs_lift"], 2),
        f"{cm_row['rel_lift_pct']:+.2f}% (p {fmt_p(cm_row['p_value'])})",
    )
    e3.metric(
        "Week 16 Lift (Decay Check)",
        f"{wk16_lift:+.2f}%",
        f"{wk16_lift - wk9_lift:+.2f} pp vs. Week 9",
    )

    st.caption(
        "Validation (from src/experiment_analysis.py): 42,000 assigned users "
        "(21,098 free delivery vs. 20,902 control; SRM p = 0.3389). "
        "Fee separation: ₹0 night treatment vs. ₹25 night control (day = ₹15 both). "
        "Pre-launch orders & GMV balanced (p > 0.50); signup tenure -2.95 days (p = 0.0088). "
        "MDE at 80% power = 0.0399 orders/user (6.13% lift)."
    )

    c1, c2 = st.columns(2)
    with c1:
        st.subheader("Weekly Night Orders / User (Weeks 9–16)")
        ew_long = exp_weekly.melt(
            id_vars="order_week",
            value_vars=["control", "free_delivery"],
            var_name="group",
            value_name="orders_per_user",
        )
        ew_long["group"] = ew_long["group"].map(
            {"control": "Control (₹25 fee)", "free_delivery": "Free Delivery (₹0 fee)"}
        )
        fig_wk = px.line(
            ew_long,
            x="order_week",
            y="orders_per_user",
            color="group",
            markers=True,
            color_discrete_map={
                "Control (₹25 fee)": "#4C78A8",
                "Free Delivery (₹0 fee)": "#D9534F",
            },
            labels={"order_week": "Week Number", "orders_per_user": "Night Orders / User", "group": ""},
        )
        fig_wk.update_xaxes(dtick=1)
        fig_wk.update_layout(height=340, legend_orientation="h", legend_y=1.12)
        st.plotly_chart(fig_wk)

    with c2:
        st.subheader("Relative Lift by Week (Novelty Decay)")
        fig_decay = px.bar(
            exp_weekly,
            x="order_week",
            y="rel_lift_pct",
            text_auto=".1f",
            labels={"order_week": "Week Number", "rel_lift_pct": "Lift vs. Control (%)"},
        )
        fig_decay.add_hline(y=0, line_dash="dash", line_color="gray")
        fig_decay.update_xaxes(dtick=1)
        fig_decay.update_layout(height=340)
        st.plotly_chart(fig_decay)

    st.subheader("City-Level Lift with 95% Confidence Intervals (Orders / User)")
    fig_ci = go.Figure(
        go.Scatter(
            x=exp_city["abs_lift"],
            y=exp_city["city"],
            mode="markers",
            marker={"size": 10, "color": "#4C78A8"},
            error_x={
                "type": "data",
                "symmetric": False,
                "array": exp_city["ci_high"] - exp_city["abs_lift"],
                "arrayminus": exp_city["abs_lift"] - exp_city["ci_low"],
            },
        )
    )
    fig_ci.add_vline(x=0, line_dash="dash", line_color="#D9534F")
    fig_ci.update_layout(
        height=280,
        xaxis_title="Lift in Night Orders per Assigned User (Treatment - Control)",
        yaxis_title="",
    )
    st.plotly_chart(fig_ci)
    st.caption("Hyderabad crosses zero (BH-FDR p = 0.0558); Bengaluru, Mumbai & Gurugram remain > 0.")

    st.divider()
    st.subheader("Interactive Counterfactual: Free-Delivery Rollout (%)")
    st.caption(
        "Projects each city's arm-level 8-week rates across all 42,000 assigned users "
        "(assumes constant unit economics and flat rollout share; actual split was 50.23% free delivery)."
    )
    free_pct = st.slider("Share of users receiving free night delivery (%)", 0, 100, 0, step=10)
    p_free = free_pct / 100.0

    city_fixed = night_store.groupby("city", as_index=False).agg(
        store_nights=("store_nights", "sum"),
        fixed_cost=("store_fixed_cost", "sum"),
    )
    cf = exp_city.merge(city_fixed, on="city", how="left")
    n_users = cf["n_treat"] + cf["n_ctrl"]
    cf["est_orders"] = n_users * (
        (1 - p_free) * cf["ctrl_orders_per_user"] + p_free * cf["treat_orders_per_user"]
    )
    cf["est_cm_bf"] = n_users * (
        (1 - p_free) * cf["ctrl_cm_bf_per_user"] + p_free * cf["treat_cm_bf_per_user"]
    )
    cf["est_net_cm"] = cf["est_cm_bf"] - cf["fixed_cost"]
    cf["est_orders_per_sn"] = cf["est_orders"] / cf["store_nights"]
    cf["be_orders_per_sn"] = (cf["fixed_cost"] / cf["store_nights"]) / (
        cf["est_cm_bf"] / cf["est_orders"]
    )

    m1, m2, m3 = st.columns(3)
    m1.metric("Est. 8-Week Night Orders", f"{cf['est_orders'].sum():,.0f}")
    m2.metric("Est. 8-Week Net Night CM", fmt_inr(cf["est_net_cm"].sum()))
    m3.metric("Profitable Cities", f"{int((cf['est_net_cm'] > 0).sum())} / 4")

    fig_cf = px.bar(
        cf,
        x="city",
        y="est_net_cm",
        color=cf["est_net_cm"] > 0,
        text_auto=".0f",
        color_discrete_map={True: "#2E8B57", False: "#D9534F"},
        labels={"city": "City", "est_net_cm": "Est. 8-Week Net Night CM (INR)", "color": "Profitable"},
    )
    fig_cf.add_hline(y=0, line_dash="dash", line_color="gray")
    fig_cf.update_layout(height=320, showlegend=False)
    st.plotly_chart(fig_cf)

    st.dataframe(
        cf[["city", "est_orders", "est_orders_per_sn", "be_orders_per_sn", "est_net_cm"]].round(2),
        hide_index=True,
    )

    with st.expander("Full A/B Test Summary Table (Primary & Guardrails)"):
        exp_show = exp_summary.copy()
        exp_show["p_value"] = exp_show["p_value"].apply(fmt_p)
        st.dataframe(
            exp_show[
                [
                    "level",
                    "metric",
                    "treat_mean",
                    "ctrl_mean",
                    "abs_lift",
                    "rel_lift_pct",
                    "ci_low",
                    "ci_high",
                    "p_value",
                    "note",
                ]
            ].round(4),
            hide_index=True,
        )

# -------------------------------------------------------------------------
# TAB 4: Q1-Q12 & CAVEATS
# -------------------------------------------------------------------------
with tab4:
    st.subheader("M3 Business Questions Summary (Q1–Q12)")
    st.dataframe(m3_summary, hide_index=True)

    st.subheader("Key Data & Modeling Caveats")
    st.markdown(
        """
- **Duplicates (Q10):** Removed `3,702` duplicate `order_id` rows (`1,133` exact + `2,569` format-shifted). Dropping `is_test == True` before deduplication removes `917` test rows + `3,685` non-test duplicates (`4,602` total excluded — identical clean output).
- **UTC → IST (Q11):** Converted `102,224` raw `legacy_pos` UTC timestamps to IST (`94,603` in clean delivered orders).
- **Refund linkage & margin reversal:** Refunds (`10,005` rows) join via `parent_order_id` onto the original delivered order's date and hour (preventing `+6 hr` timestamp drift). Net revenue reverses `22%` on refunded GMV; `276` refunded orders (`13` full, `263` partial) have `net_gmv - discount < 0`.
- **Closed window (04:00–05:59 IST):** Rider rate lookup includes hours 4 and 5, but zero orders occur there.
- **Experiment caveats:** `delivery_fee` is deterministically `₹0` vs. `₹25` at night; `signup_days_before_launch` differed by `-2.95` days (`p = 0.0088`, ~1.1% tenure gap). Counterfactual slider assumes constant unit economics and ignores Week 16 novelty decay (meaning 100% free delivery could perform worse than projected).
"""
    )
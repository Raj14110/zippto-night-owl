from pathlib import Path
import numpy as np
import pandas as pd
from scipy import stats
from statsmodels.tsa.holtwinters import ExponentialSmoothing

ROOT = Path(__file__).resolve().parent.parent
UE_PATH = ROOT / "data" / "processed" / "orders_unit_economics.csv"
DAILY_PATH = ROOT / "data" / "app" / "daily_trends.csv"
APP_DIR = ROOT / "data" / "app"
APP_DIR.mkdir(parents=True, exist_ok=True)


def run_night_vs_day_users():
    df = pd.read_csv(UE_PATH)
    required = {"customer_id", "order_date_ist", "order_hour_ist", "gmv", "cm_before_fixed"}
    missing = required - set(df.columns)
    assert not missing, f"Missing columns: {missing}. Available: {df.columns.tolist()}"

    df["order_date_ist"] = pd.to_datetime(df["order_date_ist"])
    df["is_post"] = df["order_date_ist"] >= pd.Timestamp("2026-09-28")
    df["is_night"] = df["order_hour_ist"].between(0, 3)

    post = df.loc[df["is_post"]]
    pre = df.loc[~df["is_post"]]

    # Active post-launch customers (night buyers count should match Q8: 8,968)
    cust = pd.DataFrame({"customer_id": sorted(post["customer_id"].unique())}).set_index("customer_id")
    cust = cust.join([
        post.loc[post["is_night"]].groupby("customer_id").size().rename("post_night_orders"),
        post.loc[~post["is_night"]].groupby("customer_id").size().rename("post_day_orders"),
        pre.loc[~pre["is_night"]].groupby("customer_id").size().rename("pre_day_orders"),
        post.loc[~post["is_night"]].groupby("customer_id")["gmv"].sum().rename("post_day_gmv"),
        post.loc[~post["is_night"]].groupby("customer_id")["cm_before_fixed"].sum().rename("post_day_cm_bf"),
    ]).fillna(0.0)

    cust["is_night_user"] = cust["post_night_orders"] >= 1
    cust["did_day_orders"] = cust["post_day_orders"] - cust["pre_day_orders"]

    summary = (
        cust.groupby("is_night_user")
        .agg(
            customers=("post_night_orders", "size"),
            avg_post_night_orders=("post_night_orders", "mean"),
            avg_pre_day_orders=("pre_day_orders", "mean"),
            avg_post_day_orders=("post_day_orders", "mean"),
            avg_did_day_orders=("did_day_orders", "mean"),
            pct_also_order_day=("post_day_orders", lambda x: (x > 0).mean() * 100),
            avg_post_day_gmv=("post_day_gmv", "mean"),
            avg_post_day_cm_bf=("post_day_cm_bf", "mean"),
        )
        .reset_index()
    )
    summary["segment"] = summary["is_night_user"].map(
        {True: "Night users (>=1 night order)", False: "Day-only users (0 night orders)"}
    )

    g_n = cust.loc[cust["is_night_user"]]
    g_d = cust.loc[~cust["is_night_user"]]
    _, p_pre = stats.ttest_ind(g_n["pre_day_orders"], g_d["pre_day_orders"], equal_var=False)
    _, p_post = stats.ttest_ind(g_n["post_day_orders"], g_d["post_day_orders"], equal_var=False)
    _, p_did = stats.ttest_ind(g_n["did_day_orders"], g_d["did_day_orders"], equal_var=False)

    summary["p_pre_day_diff"] = p_pre
    summary["p_post_day_diff"] = p_post
    summary["p_did_diff"] = p_did
    summary.to_csv(APP_DIR / "night_vs_day_users.csv", index=False)

    print("=== BONUS 1: Do night users order more during the day? ===")
    print(
        summary[
            ["segment", "customers", "avg_pre_day_orders", "avg_post_day_orders", "avg_did_day_orders", "pct_also_order_day"]
        ].round(2).to_string(index=False)
    )
    print(f"Welch p-values -> pre_day: {p_pre:.4g} | post_day: {p_post:.4g} | DiD (post - pre): {p_did:.4g}\n")


def run_4wk_forecast():
    daily = pd.read_csv(DAILY_PATH)
    daily["order_date_ist"] = pd.to_datetime(daily["order_date_ist"])
    night = (
        daily.loc[daily["period_band"] == "Night (00-03)"]
        .sort_values("order_date_ist")
        .set_index("order_date_ist")["orders"]
        .asfreq("D", fill_value=0)
    )

    # 14-day holdout backtest (train first 42 days, test last 14 days)
    train, test = night.iloc[:-14], night.iloc[-14:]

    # Baseline: Day-of-week average
    dow_means = train.groupby(train.index.dayofweek).mean()
    pred_dow = pd.Series([dow_means[d.dayofweek] for d in test.index], index=test.index)

    # Challenger: Holt-Winters additive trend + weekly seasonality
    hw_model = ExponentialSmoothing(
        train, trend="add", seasonal="add", seasonal_periods=7, initialization_method="estimated"
    ).fit()
    pred_hw = hw_model.forecast(14)

    def mae(y, p): return float(np.mean(np.abs(y - p)))
    def mape(y, p): return float(np.mean(np.abs((y - p) / y)) * 100)

    metrics = pd.DataFrame([
        {"model": "Day-of-week avg", "holdout_days": 14, "mae": mae(test, pred_dow), "mape_pct": mape(test, pred_dow)},
        {"model": "Holt-Winters (add, 7d)", "holdout_days": 14, "mae": mae(test, pred_hw), "mape_pct": mape(test, pred_hw)},
    ])
    winner = metrics.loc[metrics["mae"].idxmin(), "model"]
    metrics["selected"] = metrics["model"] == winner

    fc_dates = pd.date_range(night.index.max() + pd.Timedelta(days=1), periods=28, freq="D")
    if winner == "Holt-Winters (add, 7d)":
        final_fit = ExponentialSmoothing(
            night, trend="add", seasonal="add", seasonal_periods=7, initialization_method="estimated"
        ).fit()
        fc_vals = final_fit.forecast(28).values
        resid_std = float(np.std(final_fit.resid, ddof=1))
    else:
        full_dow = night.groupby(night.index.dayofweek).mean()
        fc_vals = np.array([full_dow[d.dayofweek] for d in fc_dates])
        fitted = np.array([full_dow[d.dayofweek] for d in night.index])
        resid_std = float(np.std(night.values - fitted, ddof=1))

    hist_df = pd.DataFrame({
        "date": night.index.strftime("%Y-%m-%d"),
        "kind": "actual",
        "orders": night.values.astype(float),
        "lower_95": np.nan,
        "upper_95": np.nan,
        "model": winner,
    })
    fc_df = pd.DataFrame({
        "date": fc_dates.strftime("%Y-%m-%d"),
        "kind": "forecast",
        "orders": np.round(fc_vals, 1),
        "lower_95": np.round(np.maximum(0.0, fc_vals - 1.96 * resid_std), 1),
        "upper_95": np.round(fc_vals + 1.96 * resid_std, 1),
        "model": winner,
    })
    pd.concat([hist_df, fc_df], ignore_index=True).to_csv(APP_DIR / "night_forecast_28d.csv", index=False)
    metrics.to_csv(APP_DIR / "forecast_metrics.csv", index=False)

    print("=== BONUS 2: 4-week (28-day) Night Demand Forecast ===")
    print(metrics.round(2).to_string(index=False))
    print(f"Selected: {winner} | Residual std: {resid_std:.1f}")
    print(f"Next 28 days total forecast: {fc_df['orders'].sum():,.0f} orders (avg {fc_df['orders'].mean():.1f}/night)")
    print("Saved data/app/night_forecast_28d.csv and data/app/forecast_metrics.csv")


if __name__ == "__main__":
    run_night_vs_day_users()
    run_4wk_forecast()
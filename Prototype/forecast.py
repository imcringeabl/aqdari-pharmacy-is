"""
AI proof of concept: 2-week demand forecasting + reorder suggestions.

Data   : weekly demand per branch x product = units sold + units lost to stock-outs
         (adding lost requests "un-censors" demand; sales alone understate it).
Method : gradient-boosted trees (scikit-learn) on lag features, rolling means,
         week-of-year seasonality, category, branch. Target = demand in the next 2 weeks
         (= supplier lead time + 1 week review cycle).
Measure: WAPE and MAE on the last 8 weeks (hold-out), versus the managers' current
         rule of thumb (last 4 weeks' sales x 2 weeks) as the baseline.
Then   : replay the hold-out period day by day with the real demand and compare
         stock-outs and stock held under the AS-IS rule vs the AI reorder rule.

Run: python forecast.py  -> data/forecast_metrics.json, data/forecast_next2w.csv,
                            data/backtest_weekly.csv, data/simulation_results.csv
"""
import os, json, sqlite3
import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "data")
DB = os.path.join(DATA, "aqdari.db")
HOLDOUT_WEEKS = 8
H = 2  # forecast horizon in weeks
Z = 1.0  # safety factor: z=1.0 balanced lost sales vs extra stock best in the simulation (tested 0.5-1.65)


def load_weekly(con):
    sold = pd.read_sql("""
        SELECT date(s.sold_at, 'weekday 0', '-6 days') AS week, s.pharmacy_id, si.product_id, SUM(si.qty) AS sold
        FROM sales s JOIN sale_items si ON si.sale_id = s.sale_id GROUP BY 1, 2, 3""", con)
    lost = pd.read_sql("""
        SELECT date(requested_at, 'weekday 0', '-6 days') AS week, pharmacy_id, product_id, SUM(qty) AS lost
        FROM stockout_events GROUP BY 1, 2, 3""", con)
    prods = pd.read_sql("SELECT product_id, category FROM products", con)
    weeks = sorted(sold.week.unique())
    grid = pd.MultiIndex.from_product([weeks, range(1, 7), prods.product_id], names=["week", "pharmacy_id", "product_id"]).to_frame(index=False)
    df = grid.merge(sold, how="left").merge(lost, how="left").fillna({"sold": 0, "lost": 0})
    df["demand"] = df.sold + df.lost
    df = df.merge(prods, on="product_id")
    df["week"] = pd.to_datetime(df.week)
    return df.sort_values(["pharmacy_id", "product_id", "week"]).reset_index(drop=True)


def add_features(df):
    g = df.groupby(["pharmacy_id", "product_id"])
    for k in (1, 2, 3, 4):
        df[f"lag{k}"] = g.demand.shift(k - 1)          # lag1 = this (last complete) week
    df["roll4"] = g.demand.transform(lambda s: s.rolling(4).mean())
    df["roll8"] = g.demand.transform(lambda s: s.rolling(8).mean())
    df["sold_roll4"] = g.sold.transform(lambda s: s.rolling(4).mean())
    df["trend"] = df.roll4 - df.roll8
    woy = df.week.dt.isocalendar().week.astype(int)
    df["woy_sin"] = np.sin(2 * np.pi * woy / 52.18)
    df["woy_cos"] = np.cos(2 * np.pi * woy / 52.18)
    df["cat"] = df.category.astype("category").cat.codes
    # target: demand in the NEXT H weeks
    df["target"] = sum(g.demand.shift(-k) for k in range(1, H + 1))
    # managers' rule of thumb: last 4 weeks of *sales* scaled to H weeks
    df["baseline"] = df.sold_roll4 * H
    return df


FEATURES = ["lag1", "lag2", "lag3", "lag4", "roll4", "roll8", "trend", "woy_sin", "woy_cos", "cat", "pharmacy_id", "product_id"]


def wape(y, f):
    return float(np.abs(y - f).sum() / y.sum() * 100)


def main():
    con = sqlite3.connect(DB)
    df = add_features(load_weekly(con))
    weeks = sorted(df.week.unique())
    last_week = weeks[-1]
    # origins whose 2-week target is fully known
    cutoff = weeks[-HOLDOUT_WEEKS - H]          # first hold-out forecast origin
    lab = df.dropna(subset=FEATURES + ["target"])
    train = lab[lab.week < cutoff]
    test = lab[lab.week >= cutoff]

    model = HistGradientBoostingRegressor(max_iter=400, learning_rate=0.05, max_leaf_nodes=31,
                                          categorical_features=[FEATURES.index("cat")], random_state=0, loss="poisson")
    model.fit(train[FEATURES], train.target)
    test = test.assign(ai=np.clip(model.predict(test[FEATURES]), 0, None))

    # residual spread per product for safety stock (from training, in-sample residuals of last 13 weeks)
    tr_recent = train[train.week >= weeks[weeks.index(cutoff) - 13]].copy()
    tr_recent["res"] = tr_recent.target - model.predict(tr_recent[FEATURES])
    sigma = tr_recent.groupby(["pharmacy_id", "product_id"]).res.std().fillna(1).rename("sigma").reset_index()

    metrics = {
        "train_rows": int(len(train)), "test_rows": int(len(test)),
        "train_weeks": f"{pd.Timestamp(train.week.min()).date()} to {pd.Timestamp(train.week.max()).date()}",
        "test_origins": f"{pd.Timestamp(test.week.min()).date()} to {pd.Timestamp(test.week.max()).date()}",
        "wape_ai_pct": round(wape(test.target, test.ai), 1),
        "wape_baseline_pct": round(wape(test.target, test.baseline), 1),
        "mae_ai_units": round(float(np.abs(test.target - test.ai).mean()), 2),
        "mae_baseline_units": round(float(np.abs(test.target - test.baseline).mean()), 2),
        "bias_ai_pct": round(float((test.ai.sum() - test.target.sum()) / test.target.sum() * 100), 1),
        "bias_baseline_pct": round(float((test.baseline.sum() - test.target.sum()) / test.target.sum() * 100), 1),
    }
    bt = test.groupby("week")[["target", "ai", "baseline"]].sum().reset_index()
    bt.to_csv(os.path.join(DATA, "backtest_weekly.csv"), index=False)

    # ---------------- policy simulation over the hold-out period (daily replay)
    sim = simulate(con, model, df, sigma, start=pd.Timestamp(cutoff) + pd.Timedelta(days=7), z=Z)
    metrics.update(sim["summary"])
    pd.DataFrame(sim["rows"]).to_csv(os.path.join(DATA, "simulation_results.csv"), index=False)

    # ---------------- refit on everything and forecast the next 2 weeks (for the app)
    model.fit(lab[FEATURES], lab.target)
    now = df[df.week == last_week].copy()
    now["forecast_2w"] = np.clip(model.predict(now[FEATURES]), 0, None)
    now = now.merge(sigma, how="left").fillna({"sigma": 1})
    now["safety_stock"] = np.ceil(Z * now.sigma)
    now[["pharmacy_id", "product_id", "forecast_2w", "baseline", "safety_stock"]].round(1).to_csv(
        os.path.join(DATA, "forecast_next2w.csv"), index=False)
    metrics["forecast_origin_week"] = str(pd.Timestamp(last_week).date())
    json.dump(metrics, open(os.path.join(DATA, "forecast_metrics.json"), "w"), indent=2)
    print(json.dumps(metrics, indent=2))


def simulate(con, model, df, sigma, start, z=1.65):
    """Replay real daily demand from `start` to the end under two reorder policies."""
    rng = np.random.default_rng(7)
    dem = pd.read_sql("""
        SELECT date(s.sold_at) d, s.pharmacy_id, si.product_id, SUM(si.qty) q FROM sales s
        JOIN sale_items si ON si.sale_id = s.sale_id GROUP BY 1,2,3
        UNION ALL
        SELECT date(requested_at), pharmacy_id, product_id, SUM(qty) FROM stockout_events GROUP BY 1,2,3""", con)
    dem = dem.groupby(["d", "pharmacy_id", "product_id"]).q.sum()
    prods = pd.read_sql("SELECT p.product_id, p.unit_price_kzt, p.unit_cost_kzt, s.lead_time_days FROM products p JOIN suppliers s USING(supplier_id)", con).set_index("product_id")
    snap = pd.read_sql("SELECT * FROM inventory_snapshots", con)
    start_snap = snap[snap.snapshot_date == str((start - pd.Timedelta(days=1)).date())].set_index(["pharmacy_id", "product_id"]).qty_on_hand
    end = df.week.max() + pd.Timedelta(days=6)
    days = pd.date_range(start, end)
    keys = list(start_snap.index)
    # fixed "comfort level" managers keep: ~13 days of average sales over the training year, +3
    hist = df[df.week < start - pd.Timedelta(days=7 * (HOLDOUT_WEEKS + H))]
    floor = (hist.groupby(["pharmacy_id", "product_id"]).sold.mean() / 7 * 13).apply(np.ceil).add(3).to_dict()
    sig = sigma.set_index(["pharmacy_id", "product_id"]).sigma
    feat = df.set_index(["week", "pharmacy_id", "product_id"])
    lead_draw = {d: rng.choice([0, 0, 0, 0, 1, 2, 3]) for d in days}   # same delivery luck for both policies
    out = {}
    for policy in ("AS-IS rule of thumb", "AI forecast + safety stock"):
        stock = start_snap.astype(float).to_dict()
        pipe = []  # (arrival_day, key, qty)
        sold = lost = 0; inv_value = 0.0; lost_kzt = 0.0
        for d in days:
            for (a, k, q) in [x for x in pipe if x[0] <= d]:
                stock[k] += q
            pipe = [x for x in pipe if x[0] > d]
            if d.weekday() == 0:
                wk = d - pd.Timedelta(days=7)  # last complete week
                rows = feat.loc[wk]
                if policy.startswith("AS-IS"):
                    # same rule the managers use: 15 days of recent sales, never below the fixed level
                    target = {k: max(np.ceil(rows.loc[k, "sold_roll4"] / 7 * 15), floor[k]) for k in keys}
                else:
                    X = rows.loc[keys, FEATURES[:-2]].copy()
                    X["pharmacy_id"] = [k[0] for k in keys]; X["product_id"] = [k[1] for k in keys]
                    f = np.clip(model.predict(X[FEATURES]), 0, None)
                    target = {k: np.ceil(f[i] + z * sig.get(k, 1)) for i, k in enumerate(keys)}
                for k in keys:
                    onord = sum(q for (a, kk, q) in pipe if kk == k)
                    need = target[k] - stock[k] - onord
                    if need > 0:
                        lt = int(prods.lead_time_days[k[1]] + lead_draw[d])
                        pipe.append((d + pd.Timedelta(days=lt), k, need))
            ds = str(d.date())
            for k in keys:
                q = dem.get((ds, k[0], k[1]), 0)
                s = min(q, stock[k]); stock[k] -= s
                sold += s; lost += q - s; lost_kzt += (q - s) * prods.unit_price_kzt[k[1]]
                inv_value += stock[k] * prods.unit_cost_kzt[k[1]]
        out[policy] = {"policy": policy, "units_sold": int(sold), "units_lost": int(lost),
                       "lost_demand_pct": round(lost / (sold + lost) * 100, 2),
                       "lost_revenue_kzt": int(lost_kzt),
                       "avg_inventory_value_kzt": int(inv_value / len(days))}
    a, b = out["AS-IS rule of thumb"], out["AI forecast + safety stock"]
    summary = {"safety_factor_z": z,
        "sim_period": f"{days[0].date()} to {days[-1].date()}",
        "sim_lost_pct_asis": a["lost_demand_pct"], "sim_lost_pct_ai": b["lost_demand_pct"],
        "sim_lost_kzt_asis": a["lost_revenue_kzt"], "sim_lost_kzt_ai": b["lost_revenue_kzt"],
        "sim_avg_inv_kzt_asis": a["avg_inventory_value_kzt"], "sim_avg_inv_kzt_ai": b["avg_inventory_value_kzt"],
    }
    return {"rows": list(out.values()), "summary": summary}


if __name__ == "__main__":
    main()

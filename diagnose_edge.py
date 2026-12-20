import numpy as np
import pandas as pd
from Test_run import bench_df, events_df, prices_df, run_pead_backtest

# Re-run backtest with longer horizons (20d and 60d included)
full_res = run_pead_backtest(
    events_df,
    prices_df,
    bench_df,
    horizons=[1, 5, 10, 20, 60],
    cost_per_side=0.001,
)


def summarize(label: str, df: pd.DataFrame):
  print(f"\n=== {label} ({len(df)} trades) ===")
  for h in [1, 5, 10, 20, 60]:
    col = f"excess_ret_{h}d"
    rets = df[col].dropna()
    if len(rets) < 2:
      continue
    mean_r = rets.mean() * 100
    win = (rets > 0).mean() * 100
    sharpe = (
        (rets.mean() / rets.std(ddof=1)) * np.sqrt(252 / h)
        if rets.std(ddof=1) > 0
        else 0
    )
    print(
        f"  {h:>2}d | Mean: {mean_r:+6.2f}% | Win: {win:5.1f}% | Sharpe:"
        f" {sharpe:+5.2f} | n={len(rets)}"
    )


# 1. All trades baseline
summarize("ALL TRADES", full_res)

# 2. High-conviction only (abs score >= 0.4)
summarize(
    "HIGH CONVICTION (|score| >= 0.4)",
    full_res[full_res["ai_score"].abs() >= 0.4],
)

# 3. Longs only vs Shorts only
summarize("LONGS ONLY (direction = 1)", full_res[full_res["direction"] == 1])
summarize("SHORTS ONLY (direction = -1)", full_res[full_res["direction"] == -1])
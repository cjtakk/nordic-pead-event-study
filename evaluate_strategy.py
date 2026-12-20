import numpy as np
import pandas as pd
from Test_run import results


def evaluate_horizon(
    df: pd.DataFrame, horizon_col: str, holding_days: int, n_sims: int = 10000
):
  rets = df[horizon_col].dropna().values

  if len(rets) < 2:
    print(f"\n[{horizon_col}] Not enough trades ({len(rets)}) to evaluate.")
    return

  mean_ret = np.mean(rets)
  std_ret = np.std(rets, ddof=1)
  win_rate = np.mean(rets > 0)

  # Approximate annualized Sharpe Ratio based on ~252 trading days / holding_days
  trades_per_year = 252 / holding_days
  sharpe = (mean_ret / std_ret) * np.sqrt(trades_per_year) if std_ret > 0 else 0.0

  print(f"\n=== Backtest Summary: {horizon_col} ({len(rets)} trades) ===")
  print(f"  Mean Excess Return : {mean_ret * 100:.2f}%")
  print(f"  Std Dev per Trade  : {std_ret * 100:.2f}%")
  print(f"  Win Rate           : {win_rate * 100:.1f}%")
  print(f"  Est. Annual Sharpe : {sharpe:.2f}")

  # --- Monte Carlo Bootstrap Simulation ---
  rng = np.random.default_rng(42)
  # Resample trade sequences of the same length, n_sims times
  sim_samples = rng.choice(rets, size=(n_sims, len(rets)), replace=True)

  # Compound returns for each simulated path
  equity_curves = np.cumprod(1 + sim_samples, axis=1)
  final_returns = equity_curves[:, -1] - 1

  # Calculate Max Drawdown for each simulated path
  running_max = np.maximum.accumulate(equity_curves, axis=1)
  drawdowns = (equity_curves - running_max) / running_max
  max_drawdowns = np.min(drawdowns, axis=1)

  prob_profit = np.mean(final_returns > 0) * 100
  p5_ret, p50_ret, p95_ret = np.percentile(final_returns, [5, 50, 95]) * 100
  worst_95_dd = np.percentile(max_drawdowns, 5) * 100  # 5th percentile worst DD

  print(f"--- Monte Carlo ({n_sims:,} sims) ---")
  print(f"  Probability of Profit : {prob_profit:.1f}%")
  print(f"  Median Final Return   : {p50_ret:.2f}%")
  print(f"  5th - 95th %ile Range : {p5_ret:.2f}% to {p95_ret:.2f}%")
  print(f"  95% Worst Drawdown    : {worst_95_dd:.2f}%")


if __name__ == "__main__":
  print("Running strategy evaluation & Monte Carlo on data.db results...")
  evaluate_horizon(results, "excess_ret_1d", holding_days=1)
  evaluate_horizon(results, "excess_ret_5d", holding_days=5)
  evaluate_horizon(results, "excess_ret_10d", holding_days=10)
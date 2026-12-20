import sqlite3
import numpy as np
import pandas as pd
import yfinance as yf

DB_PATH = "data.db"
BENCHMARK = "^OMXH25"
HORIZONS = [1, 5, 10, 20, 60]
COST_PER_SIDE = 0.0025  # 0.25% per side (0.50% round-trip)
ROUND_TRIP_COST = COST_PER_SIDE * 2
SCORE_THRESHOLD = 0.25


def load_events():
    conn = sqlite3.connect(DB_PATH)
    df = pd.read_sql_query(
        """
        SELECT id, ticker, release_dt, session, ai_score
        FROM events
        WHERE ticker LIKE '%.HE' AND ai_score IS NOT NULL
        ORDER BY release_dt ASC
        """,
        conn,
    )
    conn.close()
    return df


def download_prices(tickers, start_date):
    all_tickers = sorted(set(tickers + [BENCHMARK]))
    print(f"Downloading daily prices for {len(all_tickers)} tickers from {start_date}...")
    raw = yf.download(
        all_tickers,
        start=start_date,
        auto_adjust=True,
        progress=False,
        group_by="ticker",
    )
    price_dict = {}
    for t in all_tickers:
        try:
            df_t = raw[["Open", "Close"]].dropna() if len(all_tickers) == 1 else raw[t][["Open", "Close"]].dropna()
            if not df_t.empty:
                df_t.index = pd.to_datetime(df_t.index).tz_localize(None)
                price_dict[t] = df_t
        except Exception:
            continue
    return price_dict


def calc_sharpe_sortino(returns: pd.Series, horizon_days: int) -> tuple[float, float]:
    """Annualized trade-level Sharpe and Sortino ratios (MAR = 0%)."""
    s = returns.dropna()
    if len(s) < 2:
        return 0.0, 0.0

    mean_ret = s.mean()
    ann_factor = np.sqrt(252.0 / horizon_days)

    # Sharpe
    std = s.std(ddof=1)
    sharpe = (mean_ret / std) * ann_factor if std > 0 else 0.0

    # Sortino (downside deviation relative to 0% target return)
    downside = np.minimum(s, 0.0)
    downside_dev = np.sqrt(np.mean(downside ** 2))
    sortino = (mean_ret / downside_dev) * ann_factor if downside_dev > 0 else np.inf

    return sharpe, sortino


def run_backtest():
    events = load_events()
    if events.empty:
        print("No scored .HE events found in data.db.")
        return

    print(f"Loaded {len(events)} scored .HE events ({events['release_dt'].min()} to {events['release_dt'].max()}).")

    start_date = (pd.to_datetime(events["release_dt"].min()) - pd.Timedelta(days=10)).strftime("%Y-%m-%d")
    prices = download_prices(events["ticker"].unique().tolist(), start_date)

    if BENCHMARK not in prices:
        print(f"Failed to download benchmark {BENCHMARK}.")
        return

    bench_df = prices[BENCHMARK]
    results = []

    for _, row in events.iterrows():
        ticker = row["ticker"]
        score = float(row["ai_score"])
        if abs(score) < SCORE_THRESHOLD or ticker not in prices:
            continue

        px = prices[ticker]
        rel_dt = pd.to_datetime(row["release_dt"])
        session = str(row["session"]).upper()

        entry_idx = (
            px.index.searchsorted(rel_dt, side="left")
            if session == "BMO"
            else px.index.searchsorted(rel_dt, side="right")
        )
        if entry_idx >= len(px):
            continue

        entry_date = px.index[entry_idx]
        entry_open = float(px["Open"].iloc[entry_idx])

        bench_entry_idx = bench_df.index.searchsorted(entry_date, side="left")
        if bench_entry_idx >= len(bench_df):
            continue
        bench_entry_open = float(bench_df["Open"].iloc[bench_entry_idx])

        direction = 1 if score > 0 else -1
        trade = {
            "id": row["id"],
            "ticker": ticker,
            "entry_date": entry_date.strftime("%Y-%m-%d"),
            "ai_score": score,
            "side": "LONG" if direction == 1 else "SHORT",
        }

        for h in HORIZONS:
            exit_idx = entry_idx + h - 1
            bench_exit_idx = bench_entry_idx + h - 1
            if exit_idx >= len(px) or bench_exit_idx >= len(bench_df):
                trade[f"net_alpha_{h}d"] = np.nan
                continue

            stock_ret = (float(px["Close"].iloc[exit_idx]) / entry_open) - 1.0
            bench_ret = (float(bench_df["Close"].iloc[bench_exit_idx]) / bench_entry_open) - 1.0
            trade[f"net_alpha_{h}d"] = direction * (stock_ret - bench_ret) - ROUND_TRIP_COST

        results.append(trade)

    res_df = pd.DataFrame(results)
    if res_df.empty:
        print("No valid trades matched price history.")
        return

    print(
        f"\nBacktest Settings: Benchmark={BENCHMARK} | Cost={ROUND_TRIP_COST*100:.2f}% round-trip | "
        f"|ai_score| >= {SCORE_THRESHOLD}"
    )

    for label, sub in [
        ("LONG-ONLY (Tradable on Helsinki)", res_df[res_df["side"] == "LONG"]),
        ("SHORT-ONLY (Diagnostic / Signal Validation)", res_df[res_df["side"] == "SHORT"]),
        ("COMBINED (Long + Short)", res_df),
    ]:
        print(f"\n=== {label} (n={len(sub)}) ===")
        if sub.empty:
            print("  No trades.")
            continue
        print(
            f"  {'Horizon':<8} {'Trades':>6} {'Mean Alpha':>11} {'Median':>9} "
            f"{'Win Rate':>9} {'Sharpe*':>9} {'Sortino*':>10}"
        )
        for h in HORIZONS:
            s = sub[f"net_alpha_{h}d"].dropna()
            if s.empty:
                continue
            sharpe, sortino = calc_sharpe_sortino(s, h)
            print(
                f"  {f'{h}d':<8} {len(s):>6} {s.mean()*100:>10.2f}% {s.median()*100:>8.2f}% "
                f"{(s > 0).mean()*100:>8.1f}% {sharpe:>9.2f} {sortino:>10.2f}"
            )


if __name__ == "__main__":
    run_backtest()
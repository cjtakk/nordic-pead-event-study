import sqlite3
import numpy as np
import pandas as pd
import yfinance as yf


def run_pead_backtest(
    events_df: pd.DataFrame,
    prices_df: pd.DataFrame,
    bench_df: pd.DataFrame,
    horizons: list[int] = [1, 5, 10, 20, 60],
    cost_per_side: float = 0.001,
) -> pd.DataFrame:
    results = []

    prices_grouped = {
        t: g.sort_values('date').reset_index(drop=True)
        for t, g in prices_df.groupby('ticker')
    }
    bench = bench_df.sort_values('date').reset_index(drop=True)
    bench_idx_map = {d: i for i, d in enumerate(bench['date'])}

    for _, ev in events_df.iterrows():
        ticker = ev['ticker']
        if ticker not in prices_grouped:
            continue

        df = prices_grouped[ticker]
        ev_date = pd.Timestamp(ev['release_dt']).normalize()

        if ev['session'] == 'BMO':
            candidates = df[df['date'] >= ev_date]
        else:
            candidates = df[df['date'] > ev_date]

        if candidates.empty:
            continue

        entry_idx = candidates.index[0]
        entry_date = df.loc[entry_idx, 'date']
        entry_price = df.loc[entry_idx, 'open']

        if entry_date not in bench_idx_map:
            continue
        b_entry_idx = bench_idx_map[entry_date]
        b_entry_price = bench.loc[b_entry_idx, 'open']

        direction = 1 if ev['ai_score'] > 0 else -1

        row = {
            'ticker': ticker,
            'entry_date': entry_date,
            'ai_score': ev['ai_score'],
            'direction': direction,
        }

        for h in horizons:
            exit_idx = entry_idx + h
            b_exit_idx = b_entry_idx + h
            if exit_idx < len(df) and b_exit_idx < len(bench):
                exit_price = df.loc[exit_idx, 'close']
                b_exit_price = bench.loc[b_exit_idx, 'close']

                raw_ret = direction * ((exit_price - entry_price) / entry_price)
                bench_ret = direction * ((b_exit_price - b_entry_price) / b_entry_price)
                net_excess_ret = (raw_ret - bench_ret) - (2 * cost_per_side)

                row[f'excess_ret_{h}d'] = net_excess_ret
            else:
                row[f'excess_ret_{h}d'] = np.nan

        results.append(row)

    return pd.DataFrame(results)


def fetch_prices(ticker: str, start: str, end: str) -> pd.DataFrame:
    raw = yf.download(ticker, start=start, end=end, progress=False)
    if isinstance(raw.columns, pd.MultiIndex):
        raw.columns = raw.columns.get_level_values(0)
    raw = raw.reset_index()
    raw['Date'] = pd.to_datetime(raw['Date']).dt.tz_localize(None)
    return pd.DataFrame({
        'date': raw['Date'],
        'ticker': ticker,
        'open': raw['Open'],
        'close': raw['Close'],
    })


# 1. Load signals directly from your SQLite database (data.db)
conn = sqlite3.connect('data.db')
events_df = pd.read_sql_query(
    'SELECT ticker, release_dt, session, ai_score FROM events WHERE ai_score IS NOT NULL',
    conn,
)
conn.close()

# 2. Automatically download real prices for every unique ticker in your database
start_date = '2021-01-01'
end_date = '2026-12-31'

unique_tickers = events_df['ticker'].unique().tolist()
price_frames = [fetch_prices(t, start_date, end_date) for t in unique_tickers]
prices_df = pd.concat(price_frames, ignore_index=True)

# 3. Download the benchmark (S&P 500 ETF)
bench_raw = fetch_prices('SPY', start_date, end_date)
bench_df = bench_raw[['date', 'open', 'close']]

# 4. Run the backtest!
results = run_pead_backtest(events_df, prices_df, bench_df, horizons=[1, 5, 10])
print(results)
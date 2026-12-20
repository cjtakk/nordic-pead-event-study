import sqlite3
import pandas as pd
from Test_run import events_df, prices_df, results

print("=========================================")
print("1. DATABASE & DUPLICATE CHECK (data.db)")
print("=========================================")
conn = sqlite3.connect("data.db")
raw_db = pd.read_sql_query("SELECT * FROM events", conn)
conn.close()

print(f"Total rows in data.db: {len(raw_db)}")
print(f"Rows with non-null ai_score: {raw_db['ai_score'].notna().sum()}")
print(f"Unique tickers ({raw_db['ticker'].nunique()}): {sorted(raw_db['ticker'].unique().tolist())}")
print(f"Date range: {raw_db['release_dt'].min()} to {raw_db['release_dt'].max()}")

dupes = raw_db[raw_db.duplicated(subset=["ticker", "release_dt"], keep=False)]
print(f"Exact (ticker, release_dt) duplicates: {len(dupes)}")
if not dupes.empty:
    print(dupes[["id", "ticker", "release_dt", "session", "ai_score"]].head(10))

print("\nCounts per ticker:")
print(raw_db["ticker"].value_counts())

print("\n=========================================")
print("2. SESSION (BMO vs AMC) & SCORE BALANCE")
print("=========================================")
print("Session split:")
print(raw_db["session"].value_counts(dropna=False))
print("\nDirection split (based on ai_score):")
print((raw_db["ai_score"] > 0).value_counts().rename({True: "Long (>0)", False: "Short (<=0)"}))
print(f"Mean ai_score: {raw_db['ai_score'].mean():.3f} | Median: {raw_db['ai_score'].median():.3f}")

print("\n=========================================")
print("3. PRICE & RETURN SANITY CHECK")
print("=========================================")
print(f"Total price rows loaded: {len(prices_df)}")
print(f"Missing Open/Close prices: {prices_df[['open', 'close']].isna().sum().to_dict()}")
print(f"Zero or negative prices: {(prices_df['open'] <= 0).sum() + (prices_df['close'] <= 0).sum()}")

print("\nTop 5 biggest 1d WINNERS in backtest:")
print(results.nlargest(5, "excess_ret_1d")[["ticker", "entry_date", "ai_score", "direction", "excess_ret_1d"]])

print("\nTop 5 biggest 1d LOSERS in backtest:")
print(results.nsmallest(5, "excess_ret_1d")[["ticker", "entry_date", "ai_score", "direction", "excess_ret_1d"]])

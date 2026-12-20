import sqlite3
import time
import pandas as pd
import yfinance as yf

# Expanded basket of 50 liquid US stocks across all major sectors
TICKERS = [
    # Tech & Semis
    "AAPL", "MSFT", "NVDA", "GOOGL", "AMZN", "META", "TSLA", "AVGO", "AMD", "INTC",
    "CRM", "ORCL", "ADBE", "CSCO", "QCOM",
    # Financials
    "JPM", "BAC", "WFC", "C", "GS", "MS", "V", "MA", "AXP", "BLK",
    # Healthcare
    "JNJ", "UNH", "PFE", "MRK", "ABBV", "LLY", "BMY", "CVS",
    # Consumer
    "PG", "WMT", "COST", "KO", "PEP", "MCD", "NKE", "SBUX", "HD", "TGT",
    # Industrials & Energy
    "CAT", "DE", "BA", "HON", "GE", "XOM", "CVX",
]


def load_us_earnings_history(tickers: list[str], limit: int = 24):
    conn = sqlite3.connect("data.db")
    cursor = conn.cursor()

    inserted = 0

    for i, ticker in enumerate(tickers, 1):
        print(f"[{i}/{len(tickers)}] Fetching earnings history for {ticker}...")
        try:
            stock = yf.Ticker(ticker)
            ed = stock.get_earnings_dates(limit=limit)
            if ed is None or ed.empty:
                print(f"  No earnings dates found for {ticker}")
                continue

            if "Reported EPS" in ed.columns:
                ed = ed.dropna(subset=["Reported EPS"])

            ticker_added = 0
            for dt, row in ed.iterrows():
                ts = pd.Timestamp(dt)
                release_date = ts.strftime("%Y-%m-%d")
                session = "BMO" if ts.hour < 12 else "AMC"

                surprise = row.get("Surprise(%)", None)
                if pd.isna(surprise):
                    continue

                # Baseline score scaled from EPS surprise % (-1.0 to 1.0)
                score = max(-1.0, min(1.0, float(surprise) / 20.0))
                raw_text = (
                    f"Reported EPS: {row.get('Reported EPS')}, "
                    f"Estimate: {row.get('EPS Estimate')}, "
                    f"Surprise: {surprise}%"
                )

                # Skip duplicates already in data.db
                cursor.execute(
                    "SELECT COUNT(*) FROM events WHERE ticker = ? AND release_dt = ?",
                    (ticker, release_date),
                )
                if cursor.fetchone()[0] == 0:
                    cursor.execute(
                        "INSERT INTO events (ticker, release_dt, session, ai_score, raw_text) "
                        "VALUES (?, ?, ?, ?, ?)",
                        (ticker, release_date, session, round(score, 3), raw_text),
                    )
                    inserted += 1
                    ticker_added += 1

            conn.commit()
            if ticker_added > 0:
                print(f"  Added {ticker_added} new events.")
            else:
                print(f"  Already up to date.")

            # Brief pause so Yahoo Finance doesn't rate-limit the request
            time.sleep(0.3)

        except Exception as e:
            print(f"  Error fetching {ticker}: {e}")

    conn.close()
    print(f"\nDone! Inserted {inserted} new historical earnings events into data.db.")


if __name__ == "__main__":
    load_us_earnings_history(TICKERS, limit=24)
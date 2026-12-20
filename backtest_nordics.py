import warnings
warnings.filterwarnings("ignore")

import numpy as np
import pandas as pd
import yfinance as yf

# ==========================================
# 100% NORDIC UNIVERSE (OMXH + OMXS + OMXC)
# ==========================================
UNIVERSE_HE = [
    "NOKIA.HE", "NDA-FI.HE", "SAMPO.HE", "KNEBV.HE", "UPM.HE", "STERV.HE",
    "NESTE.HE", "FORTUM.HE", "ELISA.HE", "ORNBV.HE", "KESKOB.HE", "METSO.HE",
    "WRT1V.HE", "TYRES.HE", "TIETO.HE", "OUT1V.HE", "QTCOM.HE", "KEMIRA.HE",
    "VALMT.HE", "HUH1V.HE", "TOKMAN.HE", "PUUILO.HE", "RAUTE.HE", "FSKRS.HE",
    "KCR.HE", "METSB.HE", "KOJAMO.HE", "REG1V.HE", "ALMA.HE", "PON1V.HE",
]

UNIVERSE_SE = [
    "INVE-B.ST", "ATCO-A.ST", "VOLV-B.ST", "ASSA-B.ST", "SAND.ST", "SEB-A.ST",
    "SHB-A.ST", "SWED-A.ST", "ERIC-B.ST", "HM-B.ST", "ABB.ST", "ALFA.ST",
    "BOL.ST", "ESSITY-B.ST", "EVO.ST", "HEX-B.ST", "KINV-B.ST", "NIBE-B.ST",
    "SCA-B.ST", "SKF-B.ST", "TEL2-B.ST", "TELIA.ST", "GETI-B.ST", "LIFCO-B.ST",
    "SAAB-B.ST", "SKAB.ST", "SWMA.ST", "TREL-B.ST", "WALL-B.ST", "AAK.ST",
]

UNIVERSE_DK = [
    "NOVO-B.CO", "DSV.CO", "MAERSK-B.CO", "CARL-B.CO", "COLO-B.CO", "ORSTED.CO",
    "VWS.CO", "DANSKE.CO", "GMAB.CO", "NZYM-B.CO", "PNDORA.CO", "TRYG.CO",
    "DEMANT.CO", "RBREW.CO", "ROCK-B.CO", "ISS.CO", "GN.CO", "BAVA.CO",
    "FLS.CO", "JYSK.CO",
]

ALL_TICKERS = UNIVERSE_HE + UNIVERSE_SE + UNIVERSE_DK

# Market Benchmarks & Realistic Round-Trip Friction
BENCHMARKS = {
    "HE": "^OMXH25",
    "SE": "^OMXS30",
    "DK": "^OMXC25",
}
COSTS_RT = {
    "HE": 0.0050,  # 0.25% per side (Helsinki mid/small-cap friction)
    "SE": 0.0030,  # 0.15% per side (Stockholm generally tighter spreads)
    "DK": 0.0030,  # 0.15% per side (Copenhagen large-caps)
}

START_DATE = "2005-01-01"   # ~22 years (2008 GFC, 2011 Eurozone crisis, 2020, 2022)
HORIZONS = [1, 5, 10, 20, 60]
SURPRISE_MIN = 0.03         # Ignore <3% EPS noise
SURPRISE_HIGH = 0.10        # >=10% EPS surprise -> 10% position weight (else 5%)
MAX_EARNINGS_DATES = 90     # Up to ~22.5 years of quarterly releases per ticker
N_SIMS = 10000
SEED = 42


def get_market(ticker: str) -> str:
    if ticker.endswith(".HE"):
        return "HE"
    if ticker.endswith(".ST"):
        return "SE"
    return "DK"


def calc_metrics(s: pd.Series, horizon_days: int):
    s = s.dropna()
    if len(s) < 2:
        return 0.0, 0.0
    mean_ret = s.mean()
    ann = np.sqrt(252.0 / horizon_days)
    std = s.std(ddof=1)
    sharpe = (mean_ret / std) * ann if std > 0 else 0.0
    downside = np.minimum(s, 0.0)
    dd = np.sqrt(np.mean(downside ** 2))
    sortino = (mean_ret / dd) * ann if dd > 0 else np.inf
    return sharpe, sortino


def main():
    dl_tickers = sorted(set(ALL_TICKERS + list(BENCHMARKS.values())))
    print(f"Downloading prices from {START_DATE} for {len(ALL_TICKERS)} Nordic tickers + 3 benchmarks...")
    raw = yf.download(dl_tickers, start=START_DATE, auto_adjust=True, progress=False, group_by="ticker")

    prices = {}
    for t in dl_tickers:
        try:
            df_t = raw[t][["Open", "Close"]].dropna()
            if not df_t.empty:
                df_t.index = pd.to_datetime(df_t.index).tz_localize(None)
                prices[t] = df_t
        except Exception:
            continue

    sma200_map = {
        m: prices[b]["Close"].rolling(200).mean()
        for m, b in BENCHMARKS.items()
        if b in prices
    }

    print("Fetching historical earnings surprises across Helsinki, Stockholm & Copenhagen...")
    trades = []
    for i, ticker in enumerate(ALL_TICKERS, 1):
        if i % 20 == 0:
            print(f"  Progress: {i}/{len(ALL_TICKERS)} tickers...")
        if ticker not in prices:
            continue
        mkt = get_market(ticker)
        bench_sym = BENCHMARKS[mkt]
        if bench_sym not in prices:
            continue
        bench = prices[bench_sym]
        sma200 = sma200_map[mkt]
        rt_cost = COSTS_RT[mkt]
        px = prices[ticker]

        try:
            ed = yf.Ticker(ticker).get_earnings_dates(limit=MAX_EARNINGS_DATES)
        except Exception:
            continue
        if ed is None or ed.empty or "Surprise(%)" not in ed.columns:
            continue

        for dt_idx, row in ed.iterrows():
            surp_pct = row.get("Surprise(%)")
            if pd.isna(surp_pct):
                continue
            surp = float(surp_pct) / 100.0
            if abs(surp) < SURPRISE_MIN:
                continue

            ev_dt = pd.to_datetime(dt_idx).tz_localize(None).normalize()
            # Strictly next trading day Open (zero lookahead bias)
            entry_idx = px.index.searchsorted(ev_dt, side="right")
            if entry_idx >= len(px):
                continue
            entry_date = px.index[entry_idx]
            b_idx = bench.index.searchsorted(entry_date, side="left")
            if b_idx >= len(bench):
                continue

            direction = 1 if surp > 0 else -1
            weight = 0.10 if abs(surp) >= SURPRISE_HIGH else 0.05  # Conviction scaling
            b_close = bench["Close"].asof(entry_date)
            b_sma = sma200.asof(entry_date)
            regime = "BULL (>SMA200)" if (pd.notna(b_sma) and b_close > b_sma) else "BEAR (<=SMA200)"

            rec = {
                "ticker": ticker,
                "market": mkt,
                "entry_date": entry_date,
                "year": entry_date.year,
                "regime": regime,
                "side": "LONG" if direction == 1 else "SHORT",
                "surprise": surp,
                "weight": weight,
            }

            e_open = float(px["Open"].iloc[entry_idx])
            be_open = float(bench["Open"].iloc[b_idx])

            for h in HORIZONS:
                x_idx = entry_idx + h - 1
                bx_idx = b_idx + h - 1
                if x_idx >= len(px) or bx_idx >= len(bench):
                    rec[f"alpha_{h}d"] = np.nan
                    continue
                s_ret = (float(px["Close"].iloc[x_idx]) / e_open) - 1.0
                b_ret = (float(bench["Close"].iloc[bx_idx]) / be_open) - 1.0
                rec[f"alpha_{h}d"] = direction * (s_ret - b_ret) - rt_cost

            trades.append(rec)

    df = pd.DataFrame(trades)
    if df.empty:
        print("No valid Nordic trades found.")
        return

    counts = df["market"].value_counts().to_dict()
    print(f"\nTotal Nordic events: {len(df)} | Breakdown: {counts}")
    print(f"Date span: {df['entry_date'].min().date()} to {df['entry_date'].max().date()}")

    # 1. Core Performance by Side & Horizon
    for label, sub in [
        ("NORDIC LONG-ONLY", df[df["side"] == "LONG"]),
        ("NORDIC SHORT-ONLY (Diagnostic / Liquid Names)", df[df["side"] == "SHORT"]),
        ("NORDIC COMBINED", df),
    ]:
        print(f"\n=== {label} (n={len(sub)}) ===")
        print(f"  {'Horizon':<8} {'Trades':>6} {'Mean Alpha':>11} {'Median':>9} {'Win Rate':>9} {'Sharpe*':>9} {'Sortino*':>10}")
        for h in HORIZONS:
            s = sub[f"alpha_{h}d"].dropna()
            if s.empty:
                continue
            sh, so = calc_metrics(s, h)
            print(f"  {f'{h}d':<8} {len(s):>6} {s.mean()*100:>10.2f}% {s.median()*100:>8.2f}% {(s>0).mean()*100:>8.1f}% {sh:>9.2f} {so:>10.2f}")

    # 2. Country Breakdown (20d Net Alpha)
    print("\n=== BY COUNTRY (20d Net Alpha) ===")
    for mkt in ["HE", "SE", "DK"]:
        for side in ["LONG", "SHORT"]:
            s = df[(df["market"] == mkt) & (df["side"] == side)]["alpha_20d"].dropna()
            if s.empty:
                continue
            sh, so = calc_metrics(s, 20)
            print(f"  {mkt} | {side:<5} | n={len(s):>4} | Mean={s.mean()*100:>6.2f}% | Win={(s>0).mean()*100:>5.1f}% | Sharpe={sh:>5.2f} | Sortino={so:>5.2f}")

    # 3. Regime & Year-by-Year Check (20d Horizon)
    print("\n=== REGIME CHECK (20d Net Alpha) ===")
    for side in ["LONG", "SHORT"]:
        sub = df[df["side"] == side].dropna(subset=["alpha_20d"])
        print(f"\n  [{side}] By Market Regime:")
        for reg, g in sub.groupby("regime"):
            sh, _ = calc_metrics(g["alpha_20d"], 20)
            print(f"    {reg:<16} | n={len(g):>4} | Mean={g['alpha_20d'].mean()*100:>6.2f}% | Win={(g['alpha_20d']>0).mean()*100:>5.1f}% | Sharpe={sh:>5.2f}")

        print(f"  [{side}] By Calendar Year:")
        for yr, g in sub.groupby("year"):
            print(f"    {yr} | n={len(g):>4} | Mean={g['alpha_20d'].mean()*100:>6.2f}% | Win={(g['alpha_20d']>0).mean()*100:>5.1f}%")

    # 4. 10,000-Run Monte Carlo Bootstrap (20d, Conviction-Scaled 5% / 10%)
    rng = np.random.default_rng(SEED)
    print(f"\n=== MONTE CARLO BOOTSTRAP ({N_SIMS:,} runs, 20d, Conviction 5%/10%) ===")
    for side in ["LONG", "SHORT"]:
        sub = df[df["side"] == side].dropna(subset=["alpha_20d"])
        if len(sub) < 10:
            continue
        alphas = sub["alpha_20d"].to_numpy()
        p_rets = (sub["alpha_20d"] * sub["weight"]).to_numpy()
        n = len(sub)
        idx = rng.integers(0, n, size=(N_SIMS, n))
        boot_means = alphas[idx].mean(axis=1)
        ci_lo, ci_hi = np.percentile(boot_means, [2.5, 97.5]) * 100
        prob_pos = (boot_means > 0).mean() * 100

        eq = np.cumprod(1.0 + p_rets[idx], axis=1)
        rm = np.maximum.accumulate(np.hstack([np.ones((N_SIMS, 1)), eq]), axis=1)[:, 1:]
        max_dd = ((eq / rm) - 1.0).min(axis=1) * 100
        print(f"  [{side}] Mean Alpha 95% CI: {ci_lo:.2f}% to {ci_hi:.2f}% | Prob(>0): {prob_pos:.1f}% | 95th Pct Worst DD: {np.percentile(max_dd, 5):.2f}%")


if __name__ == "__main__":
    main()
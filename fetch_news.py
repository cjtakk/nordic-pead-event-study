import re
import sqlite3
from datetime import datetime
import requests
from bs4 import BeautifulSoup

API_URL = "https://api.news.eu.nasdaq.com/news/query.action"

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
    "Accept": "application/json, text/html",
}

# Keywords to catch earnings releases, interim reports, and profit warnings (EN + FI + SV)
EARNINGS_KEYWORDS = [
    "interim report",
    "half-year",
    "half year",
    "financial statement",
    "earnings",
    "profit warning",
    "guidance",
    "outlook",
    "osavuosikatsaus",
    "tilinpäätös",
    "puolivuosikatsaus",
    "tulosvaroitus",
    "ohjeistus",
    "liiketoimintakatsaus",
    "delårsrapport",
    "bokslut",
    "vinstvarning",
]

# OMX Helsinki 25 + selected mid-cap company name -> yfinance ticker lookup
COMPANY_TICKER_MAP = {
    "nokia": "NOKIA.HE",
    "nordea": "NDA-FI.HE",
    "konecranes": "KCR.HE",
    "kone": "KNEBV.HE",
    "sampo": "SAMPO.HE",
    "neste": "NESTE.HE",
    "fortum": "FORTUM.HE",
    "wärtsilä": "WRT1V.HE",
    "wartsila": "WRT1V.HE",
    "metso": "METSO.HE",
    "orion": "ORNBV.HE",
    "upm": "UPM.HE",
    "kesko": "KESKOB.HE",
    "stora enso": "STERV.HE",
    "valmet": "VALMT.HE",
    "elisa": "ELISA.HE",
    "hiab": "HIAB.HE",
    "mandatum": "MANTA.HE",
    "huhtamäki": "HUH1V.HE",
    "huhtamaki": "HUH1V.HE",
    "kemira": "KEMIRA.HE",
    "outokumpu": "OUT1V.HE",
    "tietoevry": "TIETO.HE",
    "tieto": "TIETO.HE",
    "kojamo": "KOJAMO.HE",
    "nokian tyres": "TYRES.HE",
    "nokian renkaat": "TYRES.HE",
    "bittium": "BITTI.HE",
    "qt group": "QTCOM.HE",
    "kalmar": "KALMAR.HE",
    "rebl group": "REBL.HE",
    "lassila & tikanoja": "LAT1V.HE",
    "raute": "RAUTE.HE",
}


def resolve_ticker(company: str) -> str:
    """Match only the company name using word boundaries to prevent headline collisions."""
    text = company.lower()
    for name in sorted(COMPANY_TICKER_MAP, key=len, reverse=True):
        if re.search(rf"\b{re.escape(name)}\b", text):
            return COMPANY_TICKER_MAP[name]
    return "UNKNOWN.HE"


def is_earnings_related(headline: str, category: str) -> bool:
    combined = f"{headline} {category}".lower()
    return any(kw in combined for kw in EARNINGS_KEYWORDS)


def parse_timestamp(raw_ts: str) -> tuple[str, str]:
    """Parse Nasdaq CET timestamp (e.g. '2026-12-19 01:20:00') into (date, session)."""
    try:
        dt = datetime.strptime(raw_ts[:19], "%Y-%m-%d %H:%M:%S")
        # Nasdaq Helsinki regular trading opens at 10:00 EET (09:00 CET)
        session = "BMO" if dt.hour < 9 else "AMC"
        return dt.strftime("%Y-%m-%d"), session
    except Exception:
        return datetime.now().strftime("%Y-%m-%d"), "BMO"


def fetch_article_body(url: str, max_chars: int = 4000) -> str:
    """Fetch the full press release text from Nasdaq's messageUrl."""
    if not url:
        return ""
    try:
        resp = requests.get(url, headers=HEADERS, timeout=15)
        resp.raise_for_status()
        soup = BeautifulSoup(resp.text, "html.parser")

        # Remove scripts, styles, and navigation noise
        for tag in soup(["script", "style", "noscript", "header", "footer", "nav"]):
            tag.decompose()

        text = soup.get_text(separator="\n")
        lines = [line.strip() for line in text.splitlines() if line.strip()]
        clean_text = "\n".join(lines)
        return clean_text[:max_chars]
    except Exception as e:
        print(f"    [!] Could not fetch body from {url}: {e}")
        return ""


def fetch_company_news(
    limit: int = 30,
    market: str = "Main Market, Helsinki",
    filter_earnings_only: bool = True,
    print_raw: bool = True,
):
    params = {
        "type": "json",
        "showAttachments": "true",
        "showCnsSpecific": "true",
        "showCompany": "true",
        "countResults": "true",
        "freeText": "",
        "market": market,
        "limit": limit,
        "start": 0,
    }

    print(f"Querying Nasdaq Nordic API (market='{market}', limit={limit})...")
    resp = requests.get(API_URL, params=params, headers=HEADERS, timeout=20)
    resp.raise_for_status()
    data = resp.json()

    items = data.get("results", {}).get("item", [])
    if not items:
        print("  No items returned. Try passing market='' to inspect all Nordic markets.")
        return

    conn = sqlite3.connect("data.db")
    cursor = conn.cursor()
    inserted = 0

    for i, entry in enumerate(items, 1):
        company = entry.get("company", "").strip()
        headline = entry.get("headline", "").strip()
        category = entry.get("cnsCategory", "").strip()
        published = entry.get("published", "").strip()
        url = entry.get("messageUrl", "").strip()

        if print_raw:
            print(f"  [RAW {i:>2}] {published[:16]} | {company[:22]:<22} | {headline[:65]}")

        if filter_earnings_only and not is_earnings_related(headline, category):
            continue

        release_date, session = parse_timestamp(published)
        ticker = resolve_ticker(company)

        # Skip duplicates before making an extra HTTP request for the article body
        cursor.execute(
            "SELECT COUNT(*) FROM events WHERE ticker = ? AND release_dt = ? AND raw_text LIKE ?",
            (ticker, release_date, f"%{headline[:35]}%"),
        )
        if cursor.fetchone()[0] > 0:
            continue

        body = fetch_article_body(url, max_chars=4000)
        raw_text = (
            f"Company: {company}\n"
            f"Category: {category}\n"
            f"Headline: {headline}\n"
            f"Source: {url}\n\n"
            f"{body}"
        )

        cursor.execute(
            "INSERT INTO events (ticker, release_dt, session, ai_score, raw_text) "
            "VALUES (?, ?, ?, NULL, ?)",
            (ticker, release_date, session, raw_text),
        )
        inserted += 1
        print(f"    [+] Added: {ticker} | {release_date} ({session}) | body={len(body)} chars")

    conn.commit()
    conn.close()
    print(f"\nDone! Scanned {len(items)} items, inserted {inserted} new unscored events into data.db.")


if __name__ == "__main__":
    fetch_company_news(
        limit=30,
        market="Main Market, Helsinki",
        filter_earnings_only=True,
        print_raw=True,
    )
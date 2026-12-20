import re
import sqlite3
import time
from datetime import datetime
import requests
from bs4 import BeautifulSoup

API_URL = "https://api.news.eu.nasdaq.com/news/query.action"

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
    "Accept": "application/json, text/html",
}

# Search queries to pull both negative profit warnings and positive guidance raises
SEARCH_TERMS = [
    "profit warning",
    "tulosvaroitus",
    "raises guidance",
    "lowers guidance",
]

# Expanded OMX Helsinki 25 + common mid-cap company name -> yfinance ticker map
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
    "tokmanni": "TOKMAN.HE",
    "harvia": "HARVIA.HE",
    "finnair": "FIA1S.HE",
    "yit": "YIT.HE",
    "cargotec": "CGCBV.HE",
    "fiskars": "FSKRS.HE",
    "olvi": "OLVAS.HE",
    "marimekko": "MEKKO.HE",
    "puuilo": "PUUILO.HE",
    "sanoma": "SAA1V.HE",
    "caverion": "CAV1V.HE",
    "kamux": "KAMUX.HE",
    "verkkokauppa": "VERK.HE",
    "noho partners": "NOHO.HE",
    "kempower": "KEMPOWR.HE",
    "vaisala": "VAIAS.HE",
    "alma media": "ALMA.HE",
    "atria": "ATRAV.HE",
    "hkfoods": "HKFOODS.HE",
    "ponssi": "PON1V.HE",
    "ponsse": "PON1V.HE",
    "remedy": "REMEDY.HE",
    "rovio": "ROVIO.HE",
    "talenom": "TNOM.HE",
    "aktia": "AKTIA.HE",
    "citycon": "CTY1S.HE",
}


def resolve_ticker(company: str) -> str:
    """Match only the company name using word boundaries to prevent headline collisions."""
    text = company.lower()
    for name in sorted(COMPANY_TICKER_MAP, key=len, reverse=True):
        if re.search(rf"\b{re.escape(name)}\b", text):
            return COMPANY_TICKER_MAP[name]
    return "UNKNOWN.HE"


def parse_timestamp(raw_ts: str) -> tuple[str, str]:
    try:
        dt = datetime.strptime(raw_ts[:19], "%Y-%m-%d %H:%M:%S")
        # Nasdaq Helsinki regular trading opens at 10:00 EET (09:00 CET)
        session = "BMO" if dt.hour < 9 else "AMC"
        return dt.strftime("%Y-%m-%d"), session
    except Exception:
        return datetime.now().strftime("%Y-%m-%d"), "BMO"


def fetch_article_body(url: str, max_chars: int = 4000) -> str:
    if not url:
        return ""
    try:
        resp = requests.get(url, headers=HEADERS, timeout=15)
        resp.raise_for_status()
        soup = BeautifulSoup(resp.text, "html.parser")
        for tag in soup(["script", "style", "noscript", "header", "footer", "nav"]):
            tag.decompose()
        lines = [line.strip() for line in soup.get_text(separator="\n").splitlines() if line.strip()]
        return "\n".join(lines)[:max_chars]
    except Exception as e:
        print(f"    [!] Body fetch failed for {url}: {e}")
        return ""


def bulk_load_helsinki(
    market: str = "Main Market, Helsinki",
    pages_per_term: int = 2,
    page_size: int = 50,
    fetch_body: bool = True,
    skip_unknown: bool = True,
):
    conn = sqlite3.connect("data.db")
    cursor = conn.cursor()

    total_inserted = 0
    unknown_companies = {}

    for term in SEARCH_TERMS:
        print(f"\n=== Searching '{term}' on '{market}' ===")
        for page in range(pages_per_term):
            start = page * page_size
            params = {
                "type": "json",
                "showAttachments": "true",
                "showCnsSpecific": "true",
                "showCompany": "true",
                "countResults": "true",
                "freeText": term,
                "market": market,
                "limit": page_size,
                "start": start,
            }
            try:
                resp = requests.get(API_URL, params=params, headers=HEADERS, timeout=20)
                resp.raise_for_status()
                items = resp.json().get("results", {}).get("item", [])
            except Exception as e:
                print(f"  [!] API error (start={start}): {e}")
                break

            if not items:
                print(f"  No more items at start={start}.")
                break

            print(f"  Page {page + 1}: fetched {len(items)} items (start={start})")

            for entry in items:
                company = entry.get("company", "").strip()
                headline = entry.get("headline", "").strip()
                category = entry.get("cnsCategory", "").strip()
                published = entry.get("published", "").strip()
                url = entry.get("messageUrl", "").strip()

                ticker = resolve_ticker(company)
                if ticker == "UNKNOWN.HE":
                    unknown_companies[company] = unknown_companies.get(company, 0) + 1
                    if skip_unknown:
                        continue

                release_date, session = parse_timestamp(published)

                # Skip exact or same-day duplicate headlines already in data.db
                cursor.execute(
                    "SELECT COUNT(*) FROM events WHERE ticker = ? AND release_dt = ? AND raw_text LIKE ?",
                    (ticker, release_date, f"%{headline[:35]}%"),
                )
                if cursor.fetchone()[0] > 0:
                    continue

                body = fetch_article_body(url) if fetch_body else ""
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
                total_inserted += 1
                print(f"    [+] Added: {ticker:<11} | {release_date} ({session}) | {headline[:55]}")
                time.sleep(0.2)

            conn.commit()
            time.sleep(0.4)

    conn.close()
    print(f"\nDone! Inserted {total_inserted} new historical Helsinki events into data.db.")

    if unknown_companies:
        print("\nTop unmapped companies (add these to COMPANY_TICKER_MAP if you want them):")
        for name, count in sorted(unknown_companies.items(), key=lambda x: x[1], reverse=True)[:15]:
            print(f"  {count:>2}x  {name}")


if __name__ == "__main__":
    bulk_load_helsinki(
        market="Main Market, Helsinki",
        pages_per_term=2,      # up to 100 items per search term
        page_size=50,
        fetch_body=True,       # scrapes full release text for Gemini
        skip_unknown=True,     # ignores companies not yet in COMPANY_TICKER_MAP
    )
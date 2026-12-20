import os
import re
import sqlite3
import time
from google import genai

# Initialize Gemini client (uses GEMINI_API_KEY environment variable)
import os

API_KEY = os.environ.get("GEMINI_API_KEY")
MODEL = "gemini-3.5-flash-lite"

# Free tier limit is 15 requests per minute -> 4.5s sleep keeps us safely under the limit
REQUEST_DELAY_SEC = 4.5
MAX_RETRIES = 4


def parse_score(text: str) -> float:
    """Extract a float in [-1.0, 1.0] from the model response."""
    match = re.search(r"-?\d+(?:\.\d+)?", text.strip())
    if not match:
        raise ValueError(f"Could not parse numeric score from: {text!r}")
    val = float(match.group(0))
    return max(-1.0, min(1.0, val))


def score_with_retry(prompt: str, ticker: str, event_id: int) -> float:
    for attempt in range(1, MAX_RETRIES + 1):
        try:
            response = client.models.generate_content(
                model=MODEL,
                contents=prompt,
            )
            return parse_score(response.text)
        except Exception as e:
            err_str = str(e)
            if "429" in err_str or "RESOURCE_EXHAUSTED" in err_str:
                delay_match = re.search(
                    r"retry in (\d+(?:\.\d+)?)s|retryDelay['\"]?:\s*['\"]?(\d+(?:\.\d+)?)s",
                    err_str,
                )
                wait_sec = (
                    float(delay_match.group(1) or delay_match.group(2)) + 2.0
                    if delay_match
                    else 60.0
                )
                print(
                    f"Rate limited (429) on {ticker} (id={event_id}), attempt {attempt}/{MAX_RETRIES}. "
                    f"Sleeping {wait_sec:.1f}s..."
                )
                time.sleep(wait_sec)
            elif "503" in err_str or "UNAVAILABLE" in err_str:
                wait_sec = 10.0 * (2 ** (attempt - 1))  # 10s, 20s, 40s, 80s
                print(
                    f"Server busy (503) on {ticker} (id={event_id}), attempt {attempt}/{MAX_RETRIES}. "
                    f"Sleeping {wait_sec:.1f}s..."
                )
                time.sleep(wait_sec)
            else:
                raise
    raise RuntimeError(f"Exceeded {MAX_RETRIES} retries for {ticker} (id={event_id})")


def score_unscored_events(db_path: str = "data.db"):
    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()

    cursor.execute(
        "SELECT id, ticker, raw_text FROM events WHERE ai_score IS NULL ORDER BY id ASC"
    )
    rows = cursor.fetchall()

    if not rows:
        print("No unscored events found in data.db.")
        conn.close()
        print("Done!")
        return

    print(f"Found {len(rows)} unscored events. Scoring with {MODEL} (delay={REQUEST_DELAY_SEC}s)...")

    for i, (event_id, ticker, raw_text) in enumerate(rows, 1):
        prompt = (
            "You are a quantitative financial analyst evaluating corporate earnings and guidance releases "
            "for Post-Earnings Announcement Drift (PEAD). The text may be in English, Finnish, or Swedish.\n"
            "Score the net financial sentiment and earnings/guidance surprise on a scale from -1.00 (severe "
            "negative profit warning / major guidance cut) to +1.00 (major positive profit warning / strong "
            "guidance raise), where 0.00 is neutral.\n"
            "Respond with ONLY a single number between -1.00 and 1.00.\n\n"
            f"{raw_text}"
        )

        try:
            score = score_with_retry(prompt, ticker, event_id)
            cursor.execute(
                "UPDATE events SET ai_score = ? WHERE id = ?",
                (score, event_id),
            )
            conn.commit()
            print(f"Scored {ticker} (id={event_id}): {score}")
        except Exception as e:
            print(f"Failed to score {ticker} (id={event_id}): {e}")

        if i < len(rows):
            time.sleep(REQUEST_DELAY_SEC)

    conn.close()
    print("Done!")


if __name__ == "__main__":
    score_unscored_events()
import sqlite3

conn = sqlite3.connect("data.db")
cursor = conn.cursor()

new_events = [
    (
        "MSFT",
        "2026-01-28",
        "AMC",
        None,  # NULL in SQLite -> score_events.py will fill this in!
        "Cloud revenue accelerated 31% year-over-year, beating consensus. Management raised full-year operating margin guidance due to strong enterprise AI adoption.",
    ),
    (
        "TSLA",
        "2026-01-28",
        "AMC",
        None,
        "Automotive gross margins compressed sharply below expectations amid aggressive price cuts. Management struck a cautious tone on near-term delivery growth and highlighted rising capital expenditures.",
    ),
]

cursor.executemany(
    "INSERT INTO events (ticker, release_dt, session, ai_score, raw_text) VALUES (?, ?, ?, ?, ?)",
    new_events,
)

conn.commit()
conn.close()
print("Added 2 unscored events (MSFT and TSLA) to data.db!")
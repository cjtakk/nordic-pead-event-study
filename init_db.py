import sqlite3

# Connects to (or creates) a local file named data.db
conn = sqlite3.connect('data.db')
cursor = conn.cursor()

# Create the table to store timestamped events and AI scores
cursor.execute("""
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ticker TEXT NOT NULL,
    release_dt TEXT NOT NULL,
    session TEXT NOT NULL,
    ai_score REAL,
    raw_text TEXT
)
""")

# Insert a couple of sample rows if the table is empty
cursor.execute('SELECT COUNT(*) FROM events')
if cursor.fetchone()[0] == 0:
  sample_events = [
      (
          'AAPL',
          '2026-01-29',
          'AMC',
          0.8,
          'Strong services revenue growth and raised guidance.',
      ),
      (
          'NOKIA.HE',
          '2026-01-29',
          'BMO',
          -0.7,
          'Cautious near-term telecom spending outlook.',
      ),
  ]
  cursor.executemany(
      'INSERT INTO events (ticker, release_dt, session, ai_score, raw_text)'
      ' VALUES (?, ?, ?, ?, ?)',
      sample_events,
  )

conn.commit()
conn.close()
print('Database data.db is ready!')
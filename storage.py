import hashlib
import sqlite3

def get_connection(db_path: str = "twitch.db") -> sqlite3.Connection:
    conn = sqlite3.connect(db_path, timeout=10)
    # WAL mode lets the API read live data while the streamer script is writing
    conn.execute("PRAGMA journal_mode=WAL;")
    return conn

def init_db(conn: sqlite3.Connection):
    conn.execute("""
        CREATE TABLE IF NOT EXISTS chat_messages (
            msg_id   TEXT PRIMARY KEY,
            channel  TEXT NOT NULL,
            username TEXT NOT NULL,
            message  TEXT NOT NULL,
            emote    TEXT NOT NULL,
            msg_ts   REAL NOT NULL
        )
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS hype_events (
            id            INTEGER PRIMARY KEY AUTOINCREMENT,
            channel       TEXT NOT NULL,
            spike_ts      REAL NOT NULL,
            msgs_per_sec  REAL NOT NULL,
            baseline_rate REAL NOT NULL
        )
    """)
    conn.commit()

def create_indexes(conn: sqlite3.Connection):
    conn.execute("CREATE INDEX IF NOT EXISTS idx_chat_chan_ts ON chat_messages(channel, msg_ts)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_chat_chan_emote ON chat_messages(channel, emote)")
    conn.commit()

def drop_indexes(conn: sqlite3.Connection):
    conn.execute("DROP INDEX IF EXISTS idx_chat_chan_ts")
    conn.execute("DROP INDEX IF EXISTS idx_chat_chan_emote")
    conn.commit()

def make_msg_id(channel: str, username: str, message: str, msg_ts: float) -> str:
    raw = f"{channel}|{username}|{message}|{round(msg_ts, 3)}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()

def insert_messages_batch(conn: sqlite3.Connection, rows: list) -> int:
    """Inserts a batch of messages atomically; skips exact duplicates automatically."""
    before = conn.total_changes
    with conn:
        conn.executemany(
            "INSERT OR IGNORE INTO chat_messages (msg_id, channel, username, message, emote, msg_ts) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            rows,
        )
    return conn.total_changes - before

def log_hype_event(conn: sqlite3.Connection, channel: str, spike_ts: float, rate: float, baseline: float):
    with conn:
        conn.execute(
            "INSERT INTO hype_events (channel, spike_ts, msgs_per_sec, baseline_rate) VALUES (?, ?, ?, ?)",
            (channel, spike_ts, rate, baseline),
        )

def get_top_emotes(conn: sqlite3.Connection, channel: str, top_n: int = 5):
    """Uses a CTE + DENSE_RANK() Window Function to rank the channel's hottest emotes."""
    query = """
        WITH emote_counts AS (
            SELECT emote, COUNT(*) AS uses
            FROM chat_messages
            WHERE channel = ? AND emote != 'NONE'
            GROUP BY emote
        ),
        ranked AS (
            SELECT emote, uses, DENSE_RANK() OVER (ORDER BY uses DESC) AS rnk
            FROM emote_counts
        )
        SELECT emote, uses, rnk
        FROM ranked
        WHERE rnk <= ?
        ORDER BY rnk, emote
    """
    rows = conn.execute(query, (channel.lower(), top_n)).fetchall()
    return [{"emote": r[0], "uses": r[1], "rank": r[2]} for r in rows]

def get_minute_velocity(conn: sqlite3.Connection, channel: str, limit: int = 10):
    """Buckets chat into 1-minute slices and uses LAG() to calculate minute-over-minute surge."""
    query = """
        WITH per_minute AS (
            SELECT
                CAST(msg_ts / 60 AS INTEGER) AS minute_bucket,
                COUNT(*) AS msg_count
            FROM chat_messages
            WHERE channel = ?
            GROUP BY minute_bucket
        ),
        with_delta AS (
            SELECT
                minute_bucket,
                msg_count,
                msg_count - LAG(msg_count, 1, msg_count) OVER (ORDER BY minute_bucket) AS delta_from_prev
            FROM per_minute
        )
        SELECT minute_bucket, msg_count, delta_from_prev
        FROM with_delta
        ORDER BY minute_bucket DESC
        LIMIT ?
    """
    rows = conn.execute(query, (channel.lower(), limit)).fetchall()
    return [{"minute_bucket": r[0], "msg_count": r[1], "delta_from_prev": r[2]} for r in rows]
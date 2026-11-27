"""SQLite storage: posts, tracked links, clicks and engagement metrics."""
from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone

from .config import DB_PATH

SCHEMA = """
CREATE TABLE IF NOT EXISTS posts (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    batch_id      TEXT,
    idea_key      TEXT,             -- same idea across platforms shares a key
    platform      TEXT NOT NULL,
    pillar        TEXT,
    topic         TEXT,
    body          TEXT NOT NULL,
    image_path    TEXT,
    alt_text      TEXT,
    link_slug     TEXT,
    status        TEXT NOT NULL DEFAULT 'draft',  -- draft|approved|published|failed|rejected
    scheduled_at  TEXT,             -- UTC ISO-8601
    published_at  TEXT,
    remote_id     TEXT,
    attempts      INTEGER NOT NULL DEFAULT 0,
    auto_approved INTEGER NOT NULL DEFAULT 0,  -- 1 = approved automatically, not by you
    error         TEXT,
    created_at    TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_posts_status ON posts(status, scheduled_at);

CREATE TABLE IF NOT EXISTS links (
    slug        TEXT PRIMARY KEY,
    target_url  TEXT NOT NULL,
    post_id     INTEGER,
    platform    TEXT,
    created_at  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS clicks (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    slug        TEXT NOT NULL,
    clicked_at  TEXT NOT NULL,
    referrer    TEXT
);

CREATE TABLE IF NOT EXISTS metrics (
    post_id     INTEGER PRIMARY KEY,
    fetched_at  TEXT NOT NULL,
    likes       INTEGER DEFAULT 0,
    comments    INTEGER DEFAULT 0,
    shares      INTEGER DEFAULT 0,
    saves       INTEGER DEFAULT 0,
    reach       INTEGER DEFAULT 0
);
"""


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


@contextmanager
def connect():
    conn = sqlite3.connect(DB_PATH, timeout=30)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def init_db() -> None:
    with connect() as c:
        c.executescript(SCHEMA)
        cols = {r["name"] for r in c.execute("PRAGMA table_info(posts)")}
        if "auto_approved" not in cols:  # upgrade databases created before auto-approve existed
            c.execute("ALTER TABLE posts ADD COLUMN auto_approved INTEGER NOT NULL DEFAULT 0")


def insert_post(**fields) -> int:
    fields.setdefault("created_at", now_utc())
    cols = ", ".join(fields)
    qs = ", ".join("?" for _ in fields)
    with connect() as c:
        cur = c.execute(f"INSERT INTO posts ({cols}) VALUES ({qs})", tuple(fields.values()))
        return cur.lastrowid


def update_post(post_id: int, **fields) -> None:
    sets = ", ".join(f"{k} = ?" for k in fields)
    with connect() as c:
        c.execute(f"UPDATE posts SET {sets} WHERE id = ?", (*fields.values(), post_id))


def get_post(post_id: int):
    with connect() as c:
        return c.execute("SELECT * FROM posts WHERE id = ?", (post_id,)).fetchone()


def list_posts(status: str | None = None, limit: int = 200):
    with connect() as c:
        if status:
            return c.execute(
                "SELECT * FROM posts WHERE status = ? ORDER BY scheduled_at LIMIT ?", (status, limit)
            ).fetchall()
        return c.execute("SELECT * FROM posts ORDER BY scheduled_at DESC LIMIT ?", (limit,)).fetchall()


def due_posts():
    with connect() as c:
        return c.execute(
            "SELECT * FROM posts WHERE status = 'approved' AND scheduled_at <= ? ORDER BY scheduled_at",
            (now_utc(),),
        ).fetchall()


def latest_scheduled_at():
    with connect() as c:
        row = c.execute(
            "SELECT MAX(scheduled_at) AS m FROM posts WHERE status IN ('draft','approved','published')"
        ).fetchone()
        return row["m"] if row else None

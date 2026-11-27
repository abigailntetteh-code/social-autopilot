"""Auto-approve: untouched drafts are approved 24h before posting (never late, never brand-new)."""
import os
import tempfile
from datetime import datetime, timedelta, timezone
from unittest import mock

os.environ.setdefault("AUTOPILOT_DATA_DIR", tempfile.mkdtemp())
from autopilot import db, scheduler  # noqa: E402
from autopilot.web import app  # noqa: E402


def teardown_function():
    with db.connect() as c:
        c.execute("DELETE FROM posts")


def iso(hours_from_now):
    return (datetime.now(timezone.utc) + timedelta(hours=hours_from_now)).replace(microsecond=0).isoformat()


def draft(scheduled_in, created_ago=48):
    return db.insert_post(platform="instagram", body="x", status="draft",
                          scheduled_at=iso(scheduled_in), created_at=iso(-created_ago))


def test_auto_approve_rules():
    db.init_db()
    with db.connect() as c:
        c.execute("DELETE FROM posts")
    due = draft(scheduled_in=20)                  # inside 24h window -> approve
    later = draft(scheduled_in=40)                # still >24h away -> stays draft
    fresh = draft(scheduled_in=10, created_ago=1)  # only 1h old -> gets its 6h first
    past = draft(scheduled_in=-2)                 # posting time already passed -> never auto-post late

    assert scheduler.auto_approve() == 1
    assert db.get_post(due)["status"] == "approved" and db.get_post(due)["auto_approved"] == 1
    for pid in (later, fresh, past):
        assert db.get_post(pid)["status"] == "draft"

    with mock.patch.dict(os.environ, {"AUTO_APPROVE_HOURS": "0"}):  # switched off
        draft(scheduled_in=1)
        assert scheduler.auto_approve() == 0


def test_dashboard_shows_auto_approve_time():
    db.init_db()
    with db.connect() as c:
        c.execute("DELETE FROM posts")
    draft(scheduled_in=40)
    html = app.test_client().get("/").data.decode()
    assert "Auto-approves" in html and "approved automatically 24 hours" in html


def test_old_database_is_upgraded():
    import sqlite3
    with db.connect() as c:
        c.execute("DROP TABLE posts")
        c.execute("CREATE TABLE posts (id INTEGER PRIMARY KEY, platform TEXT, body TEXT, status TEXT, "
                  "scheduled_at TEXT, created_at TEXT, attempts INTEGER DEFAULT 0, error TEXT)")
    db.init_db()
    with db.connect() as c:
        assert "auto_approved" in {r["name"] for r in c.execute("PRAGMA table_info(posts)")}
        c.execute("DROP TABLE posts")  # restore the full schema for the other tests
    db.init_db()
    assert sqlite3  # noqa

"""Collects engagement + clicks and summarises what works, so the AI learns from it."""
from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone

from . import db

log = logging.getLogger(__name__)


def refresh_metrics(days: int = 30) -> int:
    from .publishers import PUBLISHERS
    since = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()
    with db.connect() as c:
        rows = c.execute("SELECT id, platform, remote_id FROM posts WHERE status='published' "
                         "AND published_at >= ? AND remote_id IS NOT NULL", (since,)).fetchall()
    updated = 0
    for r in rows:
        m = PUBLISHERS[r["platform"]].fetch_metrics(r["remote_id"])
        if not m:
            continue
        with db.connect() as c:
            c.execute(
                "INSERT INTO metrics (post_id, fetched_at, likes, comments, shares, saves, reach) "
                "VALUES (?,?,?,?,?,?,?) ON CONFLICT(post_id) DO UPDATE SET fetched_at=excluded.fetched_at, "
                "likes=excluded.likes, comments=excluded.comments, shares=excluded.shares, "
                "saves=excluded.saves, reach=excluded.reach",
                (r["id"], db.now_utc(), m.get("likes", 0), m.get("comments", 0), m.get("shares", 0),
                 m.get("saves", 0), m.get("reach", 0)))
        updated += 1
    log.info("Refreshed metrics for %d posts", updated)
    return updated


POST_STATS_SQL = """
SELECT p.id, p.platform, p.pillar, p.topic, p.published_at,
       COALESCE(m.likes,0) likes, COALESCE(m.comments,0) comments, COALESCE(m.shares,0) shares,
       COALESCE(m.saves,0) saves, COALESCE(m.reach,0) reach,
       (SELECT COUNT(*) FROM clicks k JOIN links l ON l.slug = k.slug WHERE l.post_id = p.id) clicks
FROM posts p LEFT JOIN metrics m ON m.post_id = p.id
WHERE p.status = 'published'
"""


def score(row) -> float:
    """Weighted engagement: comments/shares/saves/clicks signal intent more than likes."""
    return row["likes"] + 3 * row["comments"] + 4 * row["shares"] + 4 * row["saves"] + 6 * row["clicks"]


def post_stats(limit: int = 100):
    with db.connect() as c:
        rows = c.execute(POST_STATS_SQL + " ORDER BY p.published_at DESC LIMIT ?", (limit,)).fetchall()
    return [dict(r, score=score(r)) for r in rows]


def totals():
    with db.connect() as c:
        by_platform = c.execute(
            "SELECT platform, COUNT(*) n FROM posts WHERE status='published' GROUP BY platform").fetchall()
        clicks = c.execute(
            "SELECT COALESCE(l.platform,'?') platform, COUNT(*) n FROM clicks k "
            "JOIN links l ON l.slug=k.slug GROUP BY l.platform").fetchall()
        pending = c.execute("SELECT COUNT(*) n FROM posts WHERE status='draft'").fetchone()["n"]
        scheduled = c.execute("SELECT COUNT(*) n FROM posts WHERE status='approved'").fetchone()["n"]
    return {
        "published": {r["platform"]: r["n"] for r in by_platform},
        "clicks": {r["platform"]: r["n"] for r in clicks},
        "pending": pending, "scheduled": scheduled,
    }


def performance_summary() -> str:
    stats = post_stats(200)
    if not stats:
        return ""
    lines = []
    by_pillar: dict[tuple, list] = {}
    for s in stats:
        by_pillar.setdefault((s["platform"], s["pillar"]), []).append(s["score"])
    lines.append("Average engagement score by platform & pillar "
                 "(likes + 3×comments + 4×shares + 4×saves + 6×link clicks):")
    for (plat, pil), vals in sorted(by_pillar.items()):
        lines.append(f"- {plat} / {pil}: {sum(vals)/len(vals):.1f} avg over {len(vals)} posts")
    top = sorted(stats, key=lambda s: s["score"], reverse=True)[:5]
    lines.append("\nTop posts (do more like these):")
    lines += [f"- [{s['platform']}/{s['pillar']}] {s['topic']} — score {s['score']}, {s['clicks']} clicks" for s in top]
    bottom = sorted(stats, key=lambda s: s["score"])[:3]
    if len(stats) > 8:
        lines.append("\nWeakest posts (avoid these angles):")
        lines += [f"- [{s['platform']}/{s['pillar']}] {s['topic']} — score {s['score']}" for s in bottom]
    return "\n".join(lines)


def recent_topics(n: int = 30) -> list[str]:
    with db.connect() as c:
        rows = c.execute("SELECT DISTINCT topic FROM posts WHERE topic IS NOT NULL "
                         "ORDER BY created_at DESC LIMIT ?", (n,)).fetchall()
    return [r["topic"] for r in rows]

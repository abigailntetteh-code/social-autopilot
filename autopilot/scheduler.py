"""The autopilot loop: publish approved posts on time, refresh metrics, keep the pipeline full."""
from __future__ import annotations

import logging
import threading
import time
from datetime import datetime, timedelta, timezone

from . import analytics, db, planner
from .config import load_brand
from .publishers import PUBLISHERS

log = logging.getLogger("autopilot.scheduler")
MAX_ATTEMPTS = 3


def auto_approve_settings() -> tuple[int, int]:
    """(hours before posting, minimum draft age in hours). AUTO_APPROVE_HOURS=0 turns it off."""
    import os
    try:
        hours = int(os.environ.get("AUTO_APPROVE_HOURS", "24"))
    except ValueError:
        hours = 24
    return max(hours, 0), MIN_DRAFT_AGE_HOURS


MIN_DRAFT_AGE_HOURS = 6  # a brand-new draft always gets at least this long for you to see it


def auto_approve_time(post) -> datetime | None:
    """When an untouched draft will be approved automatically (None if auto-approve is off)."""
    hours, min_age = auto_approve_settings()
    if not hours:
        return None
    by_schedule = datetime.fromisoformat(post["scheduled_at"]) - timedelta(hours=hours)
    by_age = datetime.fromisoformat(post["created_at"]) + timedelta(hours=min_age)
    return max(by_schedule, by_age)


def auto_approve() -> int:
    """Approve drafts you haven't reviewed once they're within the auto-approve window.

    Drafts whose posting time has already passed are left alone, so nothing old or
    out of date ever goes out late without you seeing it.
    """
    now = datetime.now(timezone.utc)
    n = 0
    for post in db.list_posts("draft", limit=1000):
        when = auto_approve_time(post)
        if when is None or datetime.fromisoformat(post["scheduled_at"]) <= now:
            continue
        if when <= now:
            db.update_post(post["id"], status="approved", auto_approved=1, attempts=0, error=None)
            log.info("Auto-approved post %s (%s, goes out %s)", post["id"], post["platform"], post["scheduled_at"])
            n += 1
    return n


def publish_due() -> int:
    n = 0
    for post in db.due_posts():
        try:
            remote_id = PUBLISHERS[post["platform"]].publish(post)
            db.update_post(post["id"], status="published", remote_id=remote_id,
                           published_at=db.now_utc(), error=None)
            log.info("Published post %s to %s (%s)", post["id"], post["platform"], remote_id)
            n += 1
        except Exception as e:
            attempts = post["attempts"] + 1
            failed = attempts >= MAX_ATTEMPTS
            # retry in 10 minutes unless out of attempts
            retry_at = (datetime.now(timezone.utc) + timedelta(minutes=10)).replace(microsecond=0).isoformat()
            db.update_post(post["id"], attempts=attempts, error=str(e)[:1000],
                           status="failed" if failed else "approved",
                           scheduled_at=post["scheduled_at"] if failed else retry_at)
            log.error("Publishing post %s failed (attempt %d): %s", post["id"], attempts, e)
    return n


def pipeline_needs_refill(brand: dict) -> bool:
    """True when less than ~3 days of content are drafted/scheduled ahead."""
    latest = db.latest_scheduled_at()
    if not latest:
        return True
    return datetime.fromisoformat(latest) < datetime.now(timezone.utc) + timedelta(days=3)


def ai_available() -> bool:
    """Auto-drafting needs an API key; on the free route you draft from the dashboard instead."""
    import os
    return bool(os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("AUTOPILOT_FAKE_AI") == "1")


def run_forever(stop: threading.Event | None = None, tick: int = 60) -> None:
    stop = stop or threading.Event()
    last_metrics = last_plan_check = 0.0
    log.info("Autopilot scheduler started")
    while not stop.is_set():
        try:
            auto_approve()
            publish_due()
            now = time.time()
            if now - last_metrics > 6 * 3600:
                analytics.refresh_metrics()
                last_metrics = now
            if now - last_plan_check > 3600:
                last_plan_check = now
                brand = load_brand()
                if pipeline_needs_refill(brand) and ai_available():
                    log.info("Pipeline running low — drafting next posts for approval")
                    planner.plan_week(brand)
        except Exception:
            log.exception("Scheduler tick failed")
        stop.wait(tick)

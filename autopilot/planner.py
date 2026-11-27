"""Turns the posting schedule into concrete time slots and asks the AI to fill them.

Result: draft posts in the database, waiting for your approval in the dashboard.
"""
from __future__ import annotations

import logging
import uuid
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from . import analytics, db, links
from .ai import ContentAIError, generate_plan, manual_prompt, parse_reply
from .config import PLATFORMS
from .images import render_carousel

log = logging.getLogger(__name__)
DAY_NAMES = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]


def upcoming_slots(brand: dict, start: date, days_ahead: int) -> dict[str, dict[str, datetime]]:
    """{iso_day: {platform: utc_datetime}} for every scheduled post in the window."""
    sched = brand["schedule"]
    tz = ZoneInfo(sched.get("timezone", "UTC"))
    now = datetime.now(timezone.utc)
    out: dict[str, dict[str, datetime]] = {}
    for offset in range(days_ahead):
        day = start + timedelta(days=offset)
        for platform in PLATFORMS:
            cfg = sched.get(platform)
            if not cfg or DAY_NAMES[day.weekday()] not in cfg.get("days", []):
                continue
            hh, mm = (int(x) for x in str(cfg["time"]).split(":"))
            when = datetime.combine(day, time(hh, mm), tzinfo=tz).astimezone(timezone.utc)
            if when > now + timedelta(minutes=30):  # leave time to approve
                out.setdefault(day.isoformat(), {})[platform] = when
    return out


def _compose(platform: str, idea: dict, brand: dict, slug: str | None) -> str:
    p = idea["posts"][platform]
    if platform == "instagram":
        core = brand.get("hashtags", {}).get("core", [])
        limit = brand.get("hashtags", {}).get("max_per_post", 8)
        tags = list(dict.fromkeys([*p.get("hashtags", []), *core]))[:limit]
        tags = [t if t.startswith("#") else f"#{t}" for t in tags]
        return p["caption"].rstrip() + ("\n\n" + " ".join(tags) if tags else "")
    text = p["text"].rstrip()
    if slug:
        text += f"\n\n👉 {links.short_url(slug)}"
    return text


def _product_url(brand: dict, name: str | None) -> str:
    """Direct link to a featured product, if its own URL is set in brand.yaml."""
    for item in [*(brand.get("products") or []), *(brand.get("free_resources") or [])]:
        if name and item.get("name") == name and item.get("url"):
            return item["url"]
    return ""


def open_slots(brand: dict, start: date | None = None):
    """Upcoming slots with no post yet -> (slots, days) where days is what the AI is asked to fill."""
    days_ahead = int(brand.get("ai", {}).get("plan_days_ahead", 7))
    start = start or datetime.now(ZoneInfo(brand["schedule"].get("timezone", "UTC"))).date()
    slots = upcoming_slots(brand, start, days_ahead)
    with db.connect() as c:
        taken = {(r["platform"], r["scheduled_at"]) for r in c.execute(
            "SELECT platform, scheduled_at FROM posts WHERE status != 'rejected'")}
    for day in list(slots):
        slots[day] = {p: t for p, t in slots[day].items() if (p, t.isoformat()) not in taken}
        if not slots[day]:
            del slots[day]
    days = [{"day": d, "platforms": sorted(slots[d])} for d in sorted(slots)]
    return slots, days


def import_ideas(brand: dict, slots: dict, ideas: list[dict]) -> int:
    """Turn AI ideas into draft posts: slides, captions, tracked links."""
    batch = uuid.uuid4().hex[:8]
    created = 0
    for idea in ideas:
        day_slots = slots.get(idea.get("day"))
        if not day_slots:
            continue
        image = ",".join(render_carousel(idea["carousel"], brand))
        idea_key = uuid.uuid4().hex[:10]
        for platform, when in day_slots.items():
            post_id = db.insert_post(
                batch_id=batch, idea_key=idea_key, platform=platform, pillar=idea["pillar"],
                topic=idea["topic"], body="", image_path=image, alt_text=idea["alt_text"],
                scheduled_at=when.isoformat(), status="draft",
            )
            slug = None
            if idea.get("include_link") and platform != "instagram":
                target = _product_url(brand, idea.get("featured_product")) or \
                    brand["links"].get(idea.get("link_target") or "booking") or brand["links"]["website"]
                slug = links.create_link(target, platform, post_id, f"autopilot-{idea['pillar']}", f"post-{post_id}")
            db.update_post(post_id, body=_compose(platform, idea, brand, slug), link_slug=slug)
            created += 1
        slots.pop(idea["day"], None)  # one idea per day
    log.info("Created %d draft posts (batch %s)", created, batch)
    return created


def plan_week(brand: dict, start: date | None = None) -> int:
    """Draft every open slot using the Claude API. Returns # of posts created."""
    slots, days = open_slots(brand, start)
    if not days:
        log.info("Nothing to plan — all upcoming slots are filled.")
        return 0
    ideas = generate_plan(brand, days, analytics.performance_summary(), analytics.recent_topics())
    return import_ideas(brand, slots, ideas)


def week_prompt(brand: dict) -> str | None:
    """Free route, step 1: the prompt to paste into the Claude app (None if nothing to plan)."""
    _, days = open_slots(brand)
    if not days:
        return None
    return manual_prompt(brand, days, analytics.performance_summary(), analytics.recent_topics())


def import_reply(brand: dict, text: str) -> int:
    """Free route, step 2: import Claude's pasted reply as drafts."""
    slots, days = open_slots(brand)
    ideas = parse_reply(text)
    wanted = {d["day"] for d in days}
    if not any(i["day"] in wanted for i in ideas):
        raise ContentAIError("None of the days in that reply are open slots — get a fresh prompt and try again.")
    return import_ideas(brand, slots, ideas)

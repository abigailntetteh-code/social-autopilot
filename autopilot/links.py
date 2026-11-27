"""Tracked short links: /go/<slug> -> your URL with UTM tags. Counts every click."""
from __future__ import annotations

import secrets
from urllib.parse import urlencode, urlparse, urlunparse, parse_qsl

from . import db
from .config import public_base_url


def with_utm(url: str, platform: str, campaign: str, content: str) -> str:
    parts = urlparse(url)
    query = dict(parse_qsl(parts.query))
    query.update({
        "utm_source": platform,
        "utm_medium": "social",
        "utm_campaign": campaign,
        "utm_content": content,
    })
    return urlunparse(parts._replace(query=urlencode(query)))


def create_link(target_url: str, platform: str, post_id: int | None, campaign: str, content: str) -> str:
    slug = secrets.token_urlsafe(5).replace("-", "").replace("_", "")[:7]
    with db.connect() as c:
        c.execute(
            "INSERT INTO links (slug, target_url, post_id, platform, created_at) VALUES (?,?,?,?,?)",
            (slug, with_utm(target_url, platform, campaign, content), post_id, platform, db.now_utc()),
        )
    return slug


def short_url(slug: str) -> str:
    return f"{public_base_url()}/go/{slug}"


def ensure_bio_link(brand: dict) -> str:
    """A permanent /go/bio link for your Instagram bio (Instagram captions can't hold links)."""
    with db.connect() as c:
        row = c.execute("SELECT slug FROM links WHERE slug = 'bio'").fetchone()
        if not row:
            target = brand["links"].get("booking") or brand["links"].get("website")
            c.execute(
                "INSERT INTO links (slug, target_url, post_id, platform, created_at) VALUES (?,?,?,?,?)",
                ("bio", with_utm(target, "instagram", "bio", "bio-link"), None, "instagram", db.now_utc()),
            )
    return short_url("bio")


def record_click(slug: str, referrer: str | None) -> str | None:
    with db.connect() as c:
        row = c.execute("SELECT target_url FROM links WHERE slug = ?", (slug,)).fetchone()
        if not row:
            return None
        c.execute("INSERT INTO clicks (slug, clicked_at, referrer) VALUES (?,?,?)",
                  (slug, db.now_utc(), (referrer or "")[:300]))
        return row["target_url"]

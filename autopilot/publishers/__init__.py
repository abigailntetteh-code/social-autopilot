"""Platform publishers. Each exposes publish(post) -> remote_id and fetch_metrics(remote_id)."""
from __future__ import annotations

from .base import PublishError
from .facebook import FacebookPublisher
from .instagram import InstagramPublisher
from .linkedin import LinkedInPublisher

PUBLISHERS = {
    "facebook": FacebookPublisher(),
    "instagram": InstagramPublisher(),
    "linkedin": LinkedInPublisher(),
}

__all__ = ["PUBLISHERS", "PublishError"]

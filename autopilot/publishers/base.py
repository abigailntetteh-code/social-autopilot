from __future__ import annotations

import logging

import requests

from ..config import MEDIA_DIR, dry_run, public_base_url

log = logging.getLogger("autopilot.publish")


class PublishError(RuntimeError):
    pass


class Publisher:
    name = "base"
    required_env: tuple[str, ...] = ()

    def configured(self) -> bool:
        from ..config import env
        return all(env(k) for k in self.required_env)

    def publish(self, post) -> str:
        if dry_run() or not self.configured():
            reason = "DRY_RUN is on" if dry_run() else f"missing {', '.join(self.required_env)}"
            log.info("[dry-run:%s] would publish post %s (%s):\n%s", self.name, post["id"], reason, post["body"])
            return f"dryrun-{self.name}-{post['id']}"
        return self._publish(post)

    def fetch_metrics(self, remote_id: str) -> dict:
        if remote_id.startswith("dryrun-") or not self.configured():
            return {}
        try:
            return self._metrics(remote_id)
        except Exception as e:  # metrics are best-effort; never crash the loop
            log.warning("metrics failed for %s %s: %s", self.name, remote_id, e)
            return {}

    # implemented by subclasses
    def _publish(self, post) -> str: ...
    def _metrics(self, remote_id: str) -> dict: ...

    # helpers
    @staticmethod
    def media(post) -> list[str]:
        """Slide filenames for this post, in order (stored comma-separated)."""
        return [f for f in (post["image_path"] or "").split(",") if f]

    @staticmethod
    def media_url(filename: str) -> str:
        return f"{public_base_url()}/media/{filename}"

    @staticmethod
    def media_file(filename: str):
        return MEDIA_DIR / filename

    @staticmethod
    def check(resp: requests.Response, what: str) -> dict:
        try:
            data = resp.json() if resp.content else {}
        except ValueError:
            data = {"raw": resp.text[:500]}
        if resp.status_code >= 400 or (isinstance(data, dict) and "error" in data):
            raise PublishError(f"{what} failed ({resp.status_code}): {data}")
        return data

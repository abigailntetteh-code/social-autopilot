"""Instagram (Business/Creator account) publishing via the Instagram Graph API.

Instagram fetches the image from a public URL, so PUBLIC_BASE_URL must be
reachable from the internet (e.g. your deployed server address).
"""
from __future__ import annotations

import time

import requests

from ..config import env, public_base_url
from .base import Publisher, PublishError
from .facebook import graph_url


class InstagramPublisher(Publisher):
    name = "instagram"
    required_env = ("IG_USER_ID", "META_PAGE_ACCESS_TOKEN")

    def _publish(self, post) -> str:
        files = self.media(post)[:10]  # Instagram carousels hold up to 10 slides
        if not files:
            raise PublishError("Instagram posts need an image")
        if "localhost" in public_base_url() or "127.0.0.1" in public_base_url():
            raise PublishError("PUBLIC_BASE_URL must be a public https URL so Instagram can fetch the image")
        token, ig = env("META_PAGE_ACCESS_TOKEN"), env("IG_USER_ID")

        if len(files) == 1:
            container = self._container({"image_url": self.media_url(files[0]), "caption": post["body"],
                                         "alt_text": post["alt_text"] or ""}, "Instagram media container")
        else:
            children = [self._container({"image_url": self.media_url(f), "is_carousel_item": "true"},
                                        f"Instagram slide {i + 1}") for i, f in enumerate(files)]
            for child in children:
                self._wait(child)
            container = self._container({"media_type": "CAROUSEL", "children": ",".join(children),
                                         "caption": post["body"]}, "Instagram carousel container")
        self._wait(container)

        published = self.check(requests.post(graph_url(f"{ig}/media_publish"), data={
            "creation_id": container, "access_token": token}, timeout=60), "Instagram publish")
        return published["id"]

    def _container(self, fields: dict, what: str) -> str:
        fields = {**fields, "access_token": env("META_PAGE_ACCESS_TOKEN")}
        return self.check(requests.post(graph_url(f"{env('IG_USER_ID')}/media"), data=fields, timeout=60), what)["id"]

    def _wait(self, container: str) -> None:
        """Wait until Instagram has downloaded and processed the media."""
        for _ in range(24):
            status = self.check(requests.get(graph_url(container), params={
                "fields": "status_code", "access_token": env("META_PAGE_ACCESS_TOKEN")}, timeout=30),
                "Instagram status")
            if status.get("status_code") == "FINISHED":
                return
            if status.get("status_code") == "ERROR":
                raise PublishError(f"Instagram could not process the media: {status}")
            time.sleep(5)
        raise PublishError("Instagram took too long to process the media")

    def _metrics(self, remote_id: str) -> dict:
        data = self.check(requests.get(graph_url(f"{remote_id}/insights"), params={
            "metric": "reach,likes,comments,shares,saved",
            "access_token": env("META_PAGE_ACCESS_TOKEN"),
        }, timeout=30), "Instagram insights")
        values = {m["name"]: (m.get("values") or [{}])[0].get("value", 0) for m in data.get("data", [])}
        return {
            "reach": values.get("reach", 0), "likes": values.get("likes", 0),
            "comments": values.get("comments", 0), "shares": values.get("shares", 0),
            "saves": values.get("saved", 0),
        }

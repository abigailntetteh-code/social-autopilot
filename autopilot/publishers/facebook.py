"""Facebook Page publishing via the Meta Graph API."""
from __future__ import annotations

import json

import requests

from ..config import env
from .base import Publisher


def graph_url(path: str) -> str:
    return f"https://graph.facebook.com/{env('META_GRAPH_VERSION', 'v24.0')}/{path}"


class FacebookPublisher(Publisher):
    name = "facebook"
    required_env = ("META_PAGE_ID", "META_PAGE_ACCESS_TOKEN")

    def _publish(self, post) -> str:
        token, page = env("META_PAGE_ACCESS_TOKEN"), env("META_PAGE_ID")
        files = self.media(post)
        if len(files) == 1:
            with open(self.media_file(files[0]), "rb") as f:
                data = self.check(requests.post(
                    graph_url(f"{page}/photos"),
                    data={"caption": post["body"], "access_token": token},
                    files={"source": f}, timeout=60), "Facebook photo post")
            return data.get("post_id") or data["id"]

        # Multi-photo post: upload each slide unpublished, then attach them all to one post
        form = {"message": post["body"], "access_token": token}
        for i, name in enumerate(files):
            with open(self.media_file(name), "rb") as f:
                photo = self.check(requests.post(
                    graph_url(f"{page}/photos"),
                    data={"published": "false", "access_token": token},
                    files={"source": f}, timeout=60), f"Facebook slide {i + 1} upload")
            form[f"attached_media[{i}]"] = json.dumps({"media_fbid": photo["id"]})
        data = self.check(requests.post(graph_url(f"{page}/feed"), data=form, timeout=60), "Facebook post")
        return data["id"]

    def _metrics(self, remote_id: str) -> dict:
        data = self.check(requests.get(graph_url(remote_id), params={
            "fields": "shares,reactions.summary(total_count).limit(0),comments.summary(total_count).limit(0)",
            "access_token": env("META_PAGE_ACCESS_TOKEN"),
        }, timeout=30), "Facebook metrics")
        return {
            "likes": data.get("reactions", {}).get("summary", {}).get("total_count", 0),
            "comments": data.get("comments", {}).get("summary", {}).get("total_count", 0),
            "shares": data.get("shares", {}).get("count", 0),
        }

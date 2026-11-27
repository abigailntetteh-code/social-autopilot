"""LinkedIn publishing via the versioned Posts + Images REST APIs.

LINKEDIN_AUTHOR_URN is either your profile (urn:li:person:XXXX, needs the
w_member_social scope) or a company page (urn:li:organization:XXXX, needs
w_organization_social and admin rights on the page).
"""
from __future__ import annotations

import re
from urllib.parse import quote

import requests

from ..config import env
from ..images import make_pdf
from .base import Publisher

API = "https://api.linkedin.com/rest"


class LinkedInPublisher(Publisher):
    name = "linkedin"
    required_env = ("LINKEDIN_ACCESS_TOKEN", "LINKEDIN_AUTHOR_URN")

    def _headers(self, json_body: bool = True) -> dict:
        h = {
            "Authorization": f"Bearer {env('LINKEDIN_ACCESS_TOKEN')}",
            "LinkedIn-Version": env("LINKEDIN_API_VERSION", "202606"),
            "X-Restli-Protocol-Version": "2.0.0",
        }
        if json_body:
            h["Content-Type"] = "application/json"
        return h

    def _upload(self, kind: str, path) -> str:
        """kind = 'images' or 'documents'. Returns the image/document URN."""
        init = self.check(requests.post(
            f"{API}/{kind}?action=initializeUpload", headers=self._headers(),
            json={"initializeUploadRequest": {"owner": env("LINKEDIN_AUTHOR_URN")}}, timeout=30,
        ), f"LinkedIn {kind} init")["value"]
        with open(path, "rb") as f:
            put = requests.put(init["uploadUrl"], data=f.read(),
                               headers={"Authorization": f"Bearer {env('LINKEDIN_ACCESS_TOKEN')}"}, timeout=180)
        self.check(put, f"LinkedIn {kind} upload")
        return init["image" if kind == "images" else "document"]

    def _publish(self, post) -> str:
        body = {
            "author": env("LINKEDIN_AUTHOR_URN"),
            "commentary": _escape_little_text(post["body"]),
            "visibility": "PUBLIC",
            "distribution": {"feedDistribution": "MAIN_FEED", "targetEntities": [],
                             "thirdPartyDistributionChannels": []},
            "lifecycleState": "PUBLISHED",
            "isReshareDisabledByAuthor": False,
        }
        files = self.media(post)
        if len(files) == 1:
            body["content"] = {"media": {"id": self._upload("images", self.media_file(files[0])),
                                         "altText": post["alt_text"] or ""}}
        elif files:
            # Slides become a PDF "document" post — LinkedIn's swipeable carousel format
            pdf = make_pdf(files, f"post-{post['id']}.pdf")
            body["content"] = {"media": {"id": self._upload("documents", pdf),
                                         "title": (post["topic"] or "Carousel")[:200]}}
        resp = requests.post(f"{API}/posts", headers=self._headers(), json=body, timeout=60)
        self.check(resp, "LinkedIn post")
        return resp.headers.get("x-restli-id", "")

    def _metrics(self, remote_id: str) -> dict:
        data = self.check(requests.get(f"{API}/socialActions/{quote(remote_id, safe='')}",
                                       headers=self._headers(False), timeout=30), "LinkedIn metrics")
        return {
            "likes": data.get("likesSummary", {}).get("totalLikes", 0),
            "comments": data.get("commentsSummary", {}).get("aggregatedTotalComments", 0),
        }


def _escape_little_text(text: str) -> str:
    """LinkedIn 'commentary' uses little-text format; these characters must be escaped."""
    for ch in "\\|{}@[]()<>#*_~":
        text = text.replace(ch, "\\" + ch)
    # Turn "#word" back into real, clickable LinkedIn hashtags
    return re.sub(r"\\#(\w+)", r"{hashtag|\\#|\1}", text)

"""Live-mode publishing against a fake Meta/LinkedIn API (no network) to check request shapes."""
import os
import tempfile
from unittest import mock

os.environ.setdefault("AUTOPILOT_DATA_DIR", tempfile.mkdtemp())

from autopilot.config import load_brand  # noqa: E402
from autopilot.images import render_carousel  # noqa: E402

ENV = {"DRY_RUN": "false", "PUBLIC_BASE_URL": "https://example.org", "META_PAGE_ID": "PAGE",
       "META_PAGE_ACCESS_TOKEN": "tok", "IG_USER_ID": "IG", "LINKEDIN_ACCESS_TOKEN": "li",
       "LINKEDIN_AUTHOR_URN": "urn:li:person:abc"}


class Resp:
    def __init__(self, data, headers=None, status=200):
        self._d, self.headers, self.status_code, self.content, self.text = data, headers or {}, status, b"x", ""

    def json(self):
        return self._d


def make_post():
    files = render_carousel(load_brand()["style_examples"][0], load_brand())
    return {"id": 1, "platform": "x", "body": "Caption #teaching", "image_path": ",".join(files),
            "alt_text": "alt", "topic": "Seating plans"}


def fake_api(calls):
    counter = iter(range(1000))

    def post(url, data=None, json=None, files=None, headers=None, timeout=None):
        calls.append(("POST", url, data, json))
        if "initializeUpload" in url:
            kind = "image" if "/images" in url else "document"
            return Resp({"value": {"uploadUrl": "https://upload", kind: f"urn:li:{kind}:1"}})
        if url.endswith("/rest/posts"):
            return Resp({}, {"x-restli-id": "urn:li:share:9"}, 201)
        return Resp({"id": f"id{next(counter)}"})

    def get(url, params=None, headers=None, timeout=None):
        calls.append(("GET", url, params, None))
        return Resp({"status_code": "FINISHED"})

    def put(url, data=None, headers=None, timeout=None):
        calls.append(("PUT", url, None, None))
        return Resp({}, status=201)

    return post, get, put


def run(platform):
    from autopilot.publishers import PUBLISHERS
    calls = []
    post, get, put = fake_api(calls)
    with mock.patch.dict(os.environ, ENV), mock.patch("requests.post", post), \
            mock.patch("requests.get", get), mock.patch("requests.put", put), mock.patch("time.sleep"):
        rid = PUBLISHERS[platform].publish(make_post())
    return rid, calls


def test_instagram_carousel():
    rid, calls = run("instagram")
    posts = [c for c in calls if c[0] == "POST"]
    assert sum(1 for c in posts if c[2].get("is_carousel_item") == "true") == 10
    parent = next(c for c in posts if c[2].get("media_type") == "CAROUSEL")
    assert len(parent[2]["children"].split(",")) == 10
    assert posts[-1][1].endswith("/IG/media_publish") and rid


def test_facebook_multi_photo():
    rid, calls = run("facebook")
    feed = [c for c in calls if c[1].endswith("/PAGE/feed")][0]
    assert sum(1 for k in feed[2] if k.startswith("attached_media")) == 10 and rid


def test_linkedin_document():
    rid, calls = run("linkedin")
    assert any("/documents?action=initializeUpload" in c[1] for c in calls)
    body = [c for c in calls if c[1].endswith("/rest/posts")][0][3]
    assert body["content"]["media"]["id"] == "urn:li:document:1"
    assert rid == "urn:li:share:9"

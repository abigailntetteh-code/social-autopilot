"""End-to-end test in offline mode (fake AI, dry-run publishing). Run: python -m pytest tests"""
import os
import tempfile

os.environ["AUTOPILOT_DATA_DIR"] = tempfile.mkdtemp()
os.environ["AUTOPILOT_FAKE_AI"] = "1"
os.environ["DRY_RUN"] = "true"

from autopilot import analytics, db, planner, scheduler  # noqa: E402
from autopilot.config import load_brand  # noqa: E402
from autopilot.publishers.linkedin import _escape_little_text  # noqa: E402
from autopilot.web import app  # noqa: E402


def test_full_flow():
    db.init_db()
    brand = load_brand()
    created = planner.plan_week(brand)
    assert created > 0
    assert planner.plan_week(brand) == 0  # no duplicate posts for filled slots

    drafts = db.list_posts("draft")
    assert {p["platform"] for p in drafts} <= {"instagram", "facebook", "linkedin"}
    for p in drafts:
        if p["platform"] == "instagram":
            assert "#" in p["body"] and "/go/" not in p["body"]  # IG links aren't clickable

    client = app.test_client()
    assert client.get("/").status_code == 200

    linked = next(p for p in drafts if p["link_slug"])
    client.post(f"/post/{linked['id']}/save", data={"body": linked["body"], "action": "now"})
    post = db.get_post(linked["id"])
    assert post["status"] == "published" and post["remote_id"].startswith("dryrun-")

    r = client.get(f"/go/{linked['link_slug']}")
    assert r.status_code == 302 and "utm_source=" in r.headers["Location"]
    assert analytics.post_stats()[0]["clicks"] == 1
    assert "Top posts" in analytics.performance_summary()

    client.post("/approve-all")
    assert db.list_posts("draft") == []
    assert scheduler.publish_due() == 0  # nothing due yet — all in the future


def test_carousel_rendering_and_pdf():
    from autopilot.images import make_pdf
    post = db.list_posts()[0]
    slides = post["image_path"].split(",")
    assert len(slides) == 10  # cover + 8 points + closing
    pdf = make_pdf(slides, "test.pdf")
    assert pdf.read_bytes()[:4] == b"%PDF"


def test_ai_refuses_unfilled_brief(monkeypatch):
    import pytest
    from autopilot import ai
    monkeypatch.delenv("AUTOPILOT_FAKE_AI")
    with pytest.raises(ai.ContentAIError, match="TODO"):
        brand = load_brand()
        brand["links"]["booking"] = "TODO: add link"
        ai.generate_plan(brand, [])


def test_linkedin_escaping():
    assert _escape_little_text("Hi (you) #careers") == "Hi \\(you\\) {hashtag|\\#|careers}"


def test_free_route_prompt_and_import():
    import json
    import pytest
    from autopilot.ai import ContentAIError, parse_reply
    with db.connect() as c:
        c.execute("DELETE FROM posts")
    brand = load_brand()
    prompt = planner.week_prompt(brand)
    assert "JSON Schema" in prompt and "Abigail" in prompt
    with pytest.raises(ContentAIError):
        parse_reply('{"ideas": [{"day": "x"}]}')  # missing fields -> readable error
    _, days = planner.open_slots(brand)
    ideas = planner.generate_plan(brand, days)  # fake AI gives a valid shape
    reply = "Sure! ```json\n" + json.dumps({"ideas": ideas}) + "\n```"
    assert planner.import_reply(brand, reply) > 0
    assert planner.week_prompt(brand) is None  # all slots now filled

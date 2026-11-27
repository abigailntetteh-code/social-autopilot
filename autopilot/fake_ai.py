"""Offline stand-in for the AI, used for demos/tests (AUTOPILOT_FAKE_AI=1). No API calls.

It reuses the style examples from brand.yaml so you can preview the design.
"""
from __future__ import annotations

_FALLBACK = {
    "category": "Example", "cover_title": "Sample carousel", "cover_subtitle": "Three quick points",
    "cover_hook": "This is placeholder content.",
    "points": [{"title": f"Point {i}", "body": "Placeholder body text for this slide."} for i in (1, 2, 3)],
    "closing_title": "The takeaway", "closing_body": "A short closing thought.", "closing_cta": "Save this.",
}


def fake_plan(brand: dict, days: list[dict]) -> list[dict]:
    examples = brand.get("style_examples") or [_FALLBACK]
    pillars = [p["name"] for p in brand.get("content_pillars", [])] or ["value"]
    ideas = []
    for i, d in enumerate(days):
        c = examples[i % len(examples)]
        pillar = pillars[i % len(pillars)]
        ideas.append({
            "day": d["day"], "pillar": pillar, "format": "carousel", "topic": f"{c['cover_title']} ({d['day']})",
            "carousel": c, "alt_text": f"Carousel: {c['cover_title']}",
            "include_link": pillar in ("offer", "product", "free_resource", "proof"), "link_target": "booking", "featured_product": "",
            "posts": {
                "instagram": {"caption": f"{c['cover_hook']}\n\n{c['closing_body']}\n\n{c['closing_cta']}",
                              "hashtags": ["#teachingtips"]},
                "facebook": {"text": f"{c['cover_title']}. {c['cover_hook']} What would you add?"},
                "linkedin": {"text": f"{c['cover_hook']}\n\n{c['closing_body']}\n\n#teaching"},
            },
        })
    return ideas

"""The AI content strategist + copywriter, powered by Claude.

One call drafts a full week: for each posting day it picks a content pillar,
writes a hook-first idea, then adapts it natively for each platform
(Instagram caption + hashtags + graphic text, Facebook post, LinkedIn post).
Past performance (what got engagement and clicks) is fed back in so the
plan keeps improving.
"""
from __future__ import annotations

import json
import logging
import os

import anthropic

log = logging.getLogger(__name__)

SYSTEM_PROMPT = """You are a senior social media strategist and direct-response copywriter \
for educators, coaches and service businesses. Your job: grow visibility, drive traffic to the \
client's links, and turn followers into booked calls and sales — without sounding salesy.

Principles you follow:
- Every post opens with a scroll-stopping first line (a specific, curiosity- or pain-driven hook). \
  The first line must work on its own, because platforms truncate after it.
- One idea per post. Concrete, specific, useful. No filler, no clichés ("In today's fast-paced world").
- Write like the brand voice described in the brief, in first person as the business owner.
- Native to each platform:
  * Instagram: caption up to ~150 words, line breaks for readability, links are NOT clickable, \
    so CTAs say "link in bio" or "comment <KEYWORD>"; hashtags go in the separate hashtags field.
  * Facebook: conversational, 40-120 words, a question to spark comments works well.
  * LinkedIn: professional but human, 120-220 words, short paragraphs, a strong opinion or \
    lesson, end with a question or clear CTA. Max 3 hashtags at the very end of the text.
- Every post is a swipeable CAROUSEL (the same slides go to all platforms):
  * category: 1-3 word series label (e.g. "Classroom systems").
  * cover_title: a specific promise, max 8 words ("What to put on your seating plan").
  * cover_subtitle: max 10 words, says what's inside ("Eight things that make it a teaching tool").
  * cover_hook: one sharp line, max 16 words, that creates tension.
  * points: value/proof posts 4-8 points; story/offer posts 0-4. Each title 1-4 words; each body \
    1-3 short sentences, max 30 words, concrete and practical — something the reader can use tomorrow.
  * closing_title: a reframe/big takeaway, max 8 words; closing_body max 35 words; \
    closing_cta: one short line (e.g. "Save this before you build yours.").
  * Match the rhythm and tone of the style examples in the brief exactly, but never copy their topic.
- The caption complements the slides (context, story, why it matters, CTA) — don't just repeat them.
- Calls to action match the pillar: value/story -> save, share, comment, follow, or free guide; \
  proof/offer -> book a call. Set include_link=true only when the post should carry a link.
- When a post features a product or free resource, set featured_product to its EXACT name from the \
  brief's products/free_resources (otherwise ""), and link_target to "lead_magnet" for free resources \
  or "booking" for paid ones. Never invent products, prices, discounts or features.
- Lead with value: even a product post must teach something useful before it offers the shortcut.
- Only share news, curriculum or policy changes listed in current_updates. If it is empty, never \
  write "update" posts and never claim anything has changed.
- Proof quotes are anonymous ("a teacher told me..."); never name or tag the commenter.
- NEVER invent testimonials, client names, numbers or results. Only use proof from the brief.
- Never make guaranteed-results or income claims. Respect the brief's 'avoid' list.
- Vary formats across the week (list, myth vs truth, story, before/after, hot take, mini case study, \
  question, checklist) and never repeat a topic from the recent-posts list."""


def _platform_schema() -> dict:
    return {
        "type": "object",
        "properties": {
            "instagram": {
                "type": "object",
                "properties": {
                    "caption": {"type": "string"},
                    "hashtags": {"type": "array", "items": {"type": "string"}},
                },
                "required": ["caption", "hashtags"],
                "additionalProperties": False,
            },
            "facebook": {
                "type": "object",
                "properties": {"text": {"type": "string"}},
                "required": ["text"],
                "additionalProperties": False,
            },
            "linkedin": {
                "type": "object",
                "properties": {"text": {"type": "string"}},
                "required": ["text"],
                "additionalProperties": False,
            },
        },
        "required": ["instagram", "facebook", "linkedin"],
        "additionalProperties": False,
    }


CAROUSEL_SCHEMA = {
    "type": "object",
    "properties": {
        "category": {"type": "string"},
        "cover_title": {"type": "string"},
        "cover_subtitle": {"type": "string"},
        "cover_hook": {"type": "string"},
        "points": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {"title": {"type": "string"}, "body": {"type": "string"}},
                "required": ["title", "body"],
                "additionalProperties": False,
            },
        },
        "closing_title": {"type": "string"},
        "closing_body": {"type": "string"},
        "closing_cta": {"type": "string"},
    },
    "required": ["category", "cover_title", "cover_subtitle", "cover_hook", "points",
                 "closing_title", "closing_body", "closing_cta"],
    "additionalProperties": False,
}

PLAN_SCHEMA = {
    "type": "object",
    "properties": {
        "ideas": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "day": {"type": "string", "description": "ISO date this idea is for"},
                    "pillar": {"type": "string"},
                    "format": {"type": "string"},
                    "topic": {"type": "string"},
                    "carousel": CAROUSEL_SCHEMA,
                    "alt_text": {"type": "string"},
                    "include_link": {"type": "boolean"},
                    "link_target": {"type": "string", "enum": ["booking", "lead_magnet", "website"]},
                    "featured_product": {"type": "string"},
                    "posts": _platform_schema(),
                },
                "required": [
                    "day", "pillar", "format", "topic", "carousel", "alt_text", "include_link", "link_target", "featured_product", "posts",
                ],
                "additionalProperties": False,
            },
        }
    },
    "required": ["ideas"],
    "additionalProperties": False,
}


class ContentAIError(RuntimeError):
    pass


def _build_user_prompt(brand: dict, days: list[dict], performance: str, recent_topics: list[str]) -> str:
    brief = {k: brand.get(k) for k in ("business", "links", "products", "free_resources", "current_updates",
                                        "content_pillars", "hashtags", "style_examples")}
    return (
        "<brand_brief>\n" + json.dumps(brief, indent=2, ensure_ascii=False) + "\n</brand_brief>\n\n"
        "<performance_so_far>\n" + (performance or "No data yet — this is the first plan.") +
        "\n</performance_so_far>\n\n"
        "<recent_topics_do_not_repeat>\n" + ("\n".join(f"- {t}" for t in recent_topics) or "none") +
        "\n</recent_topics_do_not_repeat>\n\n"
        "<posting_days>\n" + json.dumps(days, indent=2) + "\n</posting_days>\n\n"
        "Write exactly one idea per posting day listed above (same order, same 'day' value). "
        "Distribute pillars to roughly match their weights over the week, leaning toward "
        "what the performance data shows works. Always fill in all three platform versions, "
        "even if a platform is not scheduled that day (it is simply not used)."
    )


def manual_prompt(brand: dict, days: list[dict], performance: str = "", recent_topics=None) -> str:
    """The full prompt for the free route: paste it into the Claude app, paste the reply back."""
    return (
        SYSTEM_PROMPT + "\n\n" + _build_user_prompt(brand, days, performance, recent_topics or []) +
        "\n\nReply with ONLY a JSON object (no commentary, no code fences) that matches this JSON Schema:\n" +
        json.dumps(PLAN_SCHEMA, ensure_ascii=False)
    )


def _validate(value, schema: dict, path: str = "$") -> None:
    t = schema.get("type")
    types = {"object": dict, "array": list, "string": str, "boolean": bool}
    if t in types and not isinstance(value, types[t]):
        raise ContentAIError(f"{path} should be a {t}")
    if "enum" in schema and value not in schema["enum"]:
        raise ContentAIError(f"{path} must be one of {schema['enum']}")
    if t == "object":
        for key in schema.get("required", []):
            if key not in value:
                raise ContentAIError(f"{path} is missing '{key}'")
        for key, sub in schema.get("properties", {}).items():
            if key in value:
                _validate(value[key], sub, f"{path}.{key}")
    elif t == "array":
        for i, item in enumerate(value):
            _validate(item, schema.get("items", {}), f"{path}[{i}]")


def parse_reply(text: str) -> list[dict]:
    """Parse + check a plan pasted back from the Claude app. Raises ContentAIError with a readable reason."""
    text = text.strip()
    start, end = text.find("{"), text.rfind("}")  # tolerate ```json fences or a stray sentence
    if start == -1 or end == -1:
        raise ContentAIError("Couldn't find the JSON in that reply — copy Claude's whole answer.")
    try:
        data = json.loads(text[start:end + 1])
    except json.JSONDecodeError as e:
        raise ContentAIError(f"The reply isn't valid JSON ({e.msg} at line {e.lineno}). "
                             "It may have been cut off — ask Claude to 'continue' or regenerate.") from e
    _validate(data, PLAN_SCHEMA)
    return data["ideas"]


def generate_plan(brand: dict, days: list[dict], performance: str = "", recent_topics=None) -> list[dict]:
    """Return a list of ideas, each with per-platform copy. See PLAN_SCHEMA."""
    if os.environ.get("AUTOPILOT_FAKE_AI") == "1":
        from .fake_ai import fake_plan
        return fake_plan(brand, days)

    unfilled = [k for k in ("business", "links") if "TODO" in json.dumps(brand.get(k), ensure_ascii=False)]
    if unfilled:
        raise ContentAIError(f"Fill in the TODO items in config/brand.yaml ({', '.join(unfilled)}) first.")

    ai_cfg = brand.get("ai", {})
    client = anthropic.Anthropic()
    try:
        with client.beta.messages.stream(
            model=ai_cfg.get("model", "claude-opus-5-5"),
            max_tokens=64000,
            # If a request is ever declined by a safety classifier, the API retries
            # it on a fallback model automatically.
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
            system=SYSTEM_PROMPT,
            output_config={
                "effort": ai_cfg.get("effort", "high"),
                "format": {"type": "json_schema", "schema": PLAN_SCHEMA},
            },
            messages=[{"role": "user", "content": _build_user_prompt(brand, days, performance, recent_topics or [])}],
        ) as stream:
            response = stream.get_final_message()
    except anthropic.AuthenticationError as e:
        raise ContentAIError("Claude API key missing or invalid — set ANTHROPIC_API_KEY in .env") from e
    except anthropic.RateLimitError as e:
        raise ContentAIError("Claude API rate limit hit — try again in a minute") from e
    except anthropic.APIStatusError as e:
        raise ContentAIError(f"Claude API error {e.status_code}: {e.message}") from e
    except anthropic.APIConnectionError as e:
        raise ContentAIError("Could not reach the Claude API (network)") from e

    if response.stop_reason == "refusal":
        raise ContentAIError("The AI declined to write this plan — review the brand brief wording.")
    if response.stop_reason == "max_tokens":
        raise ContentAIError("Plan was cut off (too long) — lower plan_days_ahead.")

    text = next((b.text for b in response.content if b.type == "text"), "")
    ideas = json.loads(text)["ideas"]
    log.info("AI drafted %d ideas (input %s / output %s tokens)", len(ideas),
             response.usage.input_tokens, response.usage.output_tokens)
    return ideas

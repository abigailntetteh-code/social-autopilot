"""Renders branded carousel slides (1080x1350, Instagram's best-performing portrait size).

Layout follows the brand template:
  cover   : handle · CATEGORY · BIG HEADLINE · accent bar · subtitle · hook line at bottom
  point   : 01 · HEADLINE · accent bar · body · footer "1 OF 8" + handle + progress bar
  closing : BIG HEADLINE · accent bar · body · bold CTA · handle in accent colour
All colours, fonts and the handle come from the `design` section of brand.yaml.
"""
from __future__ import annotations

import uuid
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from .config import MEDIA_DIR, ROOT

W, H = 1080, 1350
X = 96                      # left margin
RIGHT = W - 95              # right edge of text / progress bar
TEXT_W = RIGHT - X

DEFAULT_DESIGN = {
    "background": "#F2F2F2",
    "accent": "#CC2E36",
    "headline": "#111111",
    "subtitle": "#333333",
    "body": "#3A3A3A",
    "muted": "#8A8A8A",
    "track": "#D9D9D9",
    "fonts": {
        "heavy": "config/fonts/Montserrat-ExtraBold.ttf",
        "bold": "config/fonts/Montserrat-Bold.ttf",
        "semibold": "config/fonts/Montserrat-SemiBold.ttf",
        "regular": "config/fonts/Montserrat-Regular.ttf",
    },
}
FALLBACKS = {
    "heavy": "DejaVuSans-Bold.ttf", "bold": "DejaVuSans-Bold.ttf",
    "semibold": "DejaVuSans-Bold.ttf", "regular": "DejaVuSans.ttf",
}


class Style:
    def __init__(self, brand: dict):
        d = {**DEFAULT_DESIGN, **(brand.get("design") or {})}
        d["fonts"] = {**DEFAULT_DESIGN["fonts"], **(d.get("fonts") or {})}
        self.d = d
        self.handle = (brand.get("business") or {}).get("instagram_handle", "")
        self._cache: dict = {}

    def color(self, key: str) -> str:
        return self.d[key]

    def font(self, weight: str, size: int):
        key = (weight, size)
        if key not in self._cache:
            path = Path(self.d["fonts"][weight])
            path = path if path.is_absolute() else ROOT / path
            try:
                self._cache[key] = ImageFont.truetype(str(path), size)
            except OSError:
                try:
                    self._cache[key] = ImageFont.truetype(FALLBACKS[weight], size)
                except OSError:
                    self._cache[key] = ImageFont.load_default(size=size)
        return self._cache[key]


def _wrap(draw, text: str, font, max_width: int) -> list[str]:
    lines, line = [], ""
    for word in text.split():
        trial = f"{line} {word}".strip()
        if draw.textlength(trial, font=font) <= max_width or not line:
            line = trial
        else:
            lines.append(line)
            line = word
    if line:
        lines.append(line)
    # Don't leave a lone "A"/"I" dangling at the end of a line — push it down
    for i in range(len(lines) - 1):
        head, _, last = lines[i].rpartition(" ")
        if head and len(last) == 1 and draw.textlength(f"{last} {lines[i + 1]}", font=font) <= max_width:
            lines[i], lines[i + 1] = head, f"{last} {lines[i + 1]}"
    return lines


def _fit(draw, text, style, weight, sizes, max_lines, width=TEXT_W):
    """Largest size from `sizes` at which text wraps into <= max_lines lines."""
    for size in sizes:
        font = style.font(weight, size)
        lines = _wrap(draw, text, font, width)
        if len(lines) <= max_lines:
            return font, size, lines
    return font, size, lines


def _canvas(style):
    img = Image.new("RGB", (W, H), style.color("background"))
    return img, ImageDraw.Draw(img)


def _lines(draw, lines, font, color, baseline, spacing):
    for ln in lines:
        draw.text((X, baseline), ln, font=font, fill=color, anchor="ls")
        baseline += spacing
    return baseline - spacing  # baseline of the last line


def _save(img) -> str:
    name = f"{uuid.uuid4().hex[:12]}.jpg"
    img.save(MEDIA_DIR / name, "JPEG", quality=94)
    return name


# ── slide types ────────────────────────────────────────────────────────────

def cover_slide(style, category: str, title: str, subtitle: str, hook: str) -> str:
    img, draw = _canvas(style)
    if style.handle:
        draw.text((X, 232), style.handle, font=style.font("bold", 37), fill=style.color("muted"), anchor="ls")
    if category:
        draw.text((X, 335), category.upper(), font=style.font("heavy", 38), fill=style.color("accent"), anchor="ls")

    font, size, lines = _fit(draw, title.upper(), style, "heavy", (100, 92, 84, 76, 68), 3)
    last = _lines(draw, lines, font, style.color("headline"), 400 + int(size * 0.73), int(size * 1.12))
    bar_top = last + 63
    draw.rectangle([X, bar_top, X + 180, bar_top + 12], fill=style.color("accent"))

    sub_font = style.font("semibold", 50)
    sub_lines = _wrap(draw, subtitle, sub_font, TEXT_W)[:3]
    _lines(draw, sub_lines, sub_font, style.color("subtitle"), bar_top + 12 + 106, 67)

    if hook:
        hook_font = style.font("regular", 40)
        hook_lines = _wrap(draw, hook, hook_font, TEXT_W)[:2]
        _lines(draw, hook_lines, hook_font, style.color("subtitle"), 1203 - 56 * (len(hook_lines) - 1), 56)
    return _save(img)


def point_slide(style, index: int, total: int, title: str, body: str) -> str:
    img, draw = _canvas(style)
    draw.text((X, 280), f"{index:02d}", font=style.font("heavy", 72), fill=style.color("accent"), anchor="ls")

    font, size, lines = _fit(draw, title.upper(), style, "heavy", (84, 76, 68), 3)
    last = _lines(draw, lines, font, style.color("headline"), 352 + int(size * 0.74), int(size * 1.11))
    bar_top = last + 55
    draw.rectangle([X, bar_top, X + 121, bar_top + 10], fill=style.color("accent"))

    room = 1080 - (bar_top + 130)  # space left above the footer
    for body_size, spacing in ((47, 68), (42, 61), (38, 55)):
        bfont = style.font("regular", body_size)
        blines = _wrap(draw, body, bfont, TEXT_W)
        if len(blines) * spacing <= room:
            break
    _lines(draw, blines, bfont, style.color("body"), bar_top + 10 + 120, spacing)

    draw.text((X, 1150), f"{index} OF {total}", font=style.font("bold", 32), fill=style.color("subtitle"), anchor="ls")
    if style.handle:
        draw.text((RIGHT, 1150), style.handle, font=style.font("bold", 33), fill=style.color("muted"), anchor="rs")
    draw.rectangle([X, 1180, RIGHT, 1188], fill=style.color("track"))
    draw.rectangle([X, 1180, X + int(TEXT_W * index / total), 1188], fill=style.color("accent"))
    return _save(img)


def closing_slide(style, title: str, body: str, cta: str) -> str:
    img, draw = _canvas(style)
    font, size, lines = _fit(draw, title.upper(), style, "heavy", (92, 84, 76, 68), 3)
    bfont = style.font("regular", 47)
    blines = _wrap(draw, body, bfont, TEXT_W)[:5]
    cfont = style.font("bold", 47)
    clines = _wrap(draw, cta, cfont, TEXT_W)[:2] if cta else []

    # Measure the whole block, then anchor it so the handle sits near the bottom
    head_h = int(size * 0.7) + int(size * 1.1) * (len(lines) - 1)
    block = head_h + 62 + 10 + 116 + 70 * (len(blines) - 1) + (138 + 60 * (len(clines) - 1) if clines else 0) + 114
    top = max(200, 1245 - block)

    last = _lines(draw, lines, font, style.color("headline"), top + int(size * 0.7), int(size * 1.1))
    bar_top = last + 62
    draw.rectangle([X, bar_top, X + 121, bar_top + 10], fill=style.color("accent"))
    y = _lines(draw, blines, bfont, style.color("body"), bar_top + 10 + 116, 70)
    if clines:
        y = _lines(draw, clines, cfont, style.color("headline"), y + 138, 60)
    if style.handle:
        draw.text((X, y + 114), style.handle, font=style.font("bold", 47), fill=style.color("accent"), anchor="ls")
    return _save(img)


def render_carousel(carousel: dict, brand: dict) -> list[str]:
    """Render all slides for one post. Returns filenames in MEDIA_DIR, in order."""
    style = Style(brand)
    points = (carousel.get("points") or [])[:8]  # cover + 8 + closing = 10, Instagram's max
    files = [cover_slide(style, carousel.get("category", ""), carousel["cover_title"],
                         carousel.get("cover_subtitle", ""), carousel.get("cover_hook", ""))]
    for i, p in enumerate(points, 1):
        files.append(point_slide(style, i, len(points), p["title"], p["body"]))
    files.append(closing_slide(style, carousel["closing_title"], carousel.get("closing_body", ""),
                               carousel.get("closing_cta", "")))
    return files


def make_pdf(filenames: list[str], out_name: str) -> Path:
    """Combine slides into a PDF — LinkedIn shows PDFs as a swipeable document carousel."""
    pages = [Image.open(MEDIA_DIR / f).convert("RGB") for f in filenames]
    out = MEDIA_DIR / out_name
    pages[0].save(out, "PDF", save_all=True, append_images=pages[1:], resolution=150)
    return out

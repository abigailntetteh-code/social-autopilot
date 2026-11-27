"""Approval dashboard + tracked-link redirects + public media hosting."""
from __future__ import annotations

import hmac
import logging
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from flask import Flask, Response, abort, redirect, render_template_string, request, send_from_directory, url_for

from . import analytics, db, links, planner
from .ai import ContentAIError
from .config import MEDIA_DIR, dry_run, env, load_brand
from .publishers import PUBLISHERS
from .scheduler import auto_approve_settings, auto_approve_time

log = logging.getLogger(__name__)
app = Flask(__name__)


# ── Auth: the dashboard is password-protected; /go and /media stay public ──
@app.before_request
def require_login():
    if request.path.startswith(("/go/", "/media/", "/healthz")):
        return None
    password = env("DASHBOARD_PASSWORD")
    if not password:
        if request.host.split(":")[0] in ("localhost", "127.0.0.1"):
            return None  # fine on your own computer
        # Online without a password, anyone could approve or post as you — refuse.
        return Response("Set DASHBOARD_PASSWORD in your hosting Variables to open the dashboard.", 403)
    auth = request.authorization
    if not auth or not hmac.compare_digest(auth.password or "", password):
        return Response("Login required", 401, {"WWW-Authenticate": 'Basic realm="Social Autopilot"'})
    return None


def _tz():
    return ZoneInfo(load_brand()["schedule"].get("timezone", "UTC"))


def local(iso: str | None) -> str:
    if not iso:
        return ""
    return datetime.fromisoformat(iso).astimezone(_tz()).strftime("%a %d %b, %H:%M")


def local_input(iso: str | None) -> str:
    return datetime.fromisoformat(iso).astimezone(_tz()).strftime("%Y-%m-%dT%H:%M") if iso else ""


app.jinja_env.filters["local"] = local
app.jinja_env.filters["local_input"] = local_input


@app.get("/healthz")
def healthz():
    return "ok"


@app.get("/go/<slug>")
def go(slug):
    target = links.record_click(slug, request.referrer)
    if not target:
        abort(404)
    return redirect(target, code=302)


@app.get("/media/<path:filename>")
def media(filename):
    return send_from_directory(MEDIA_DIR, filename)


@app.get("/")
def index():
    tab = request.args.get("tab", "pending")
    status = {"pending": "draft", "scheduled": "approved", "published": "published", "failed": "failed"}[tab]
    posts = db.list_posts(status)
    stats = {s["id"]: s for s in analytics.post_stats(500)} if tab == "published" else {}
    if tab == "published":
        posts = sorted(posts, key=lambda p: p["published_at"] or "", reverse=True)
    brand = load_brand()
    return render_template_string(
        TEMPLATE, tab=tab, posts=posts, stats=stats, totals=analytics.totals(),
        auto_at=lambda p: local(t.isoformat()) if (t := auto_approve_time(p)) else None,
        auto_hours=auto_approve_settings()[0],
        connected={k: p.configured() for k, p in PUBLISHERS.items()}, dry=dry_run(),
        bio_link=links.ensure_bio_link(brand), brand=brand, message=request.args.get("msg"),
        short_url=links.short_url,
    )


@app.post("/post/<int:post_id>/save")
def save(post_id):
    post = db.get_post(post_id) or abort(404)
    action = request.form.get("action", "save")
    fields = {"body": request.form.get("body", post["body"])}
    when = request.form.get("scheduled_at")
    if when:
        fields["scheduled_at"] = (datetime.fromisoformat(when).replace(tzinfo=_tz())
                                  .astimezone(timezone.utc).isoformat())
    if action == "approve":
        fields.update(status="approved", attempts=0, error=None, auto_approved=0)
    elif action == "reject":
        fields["status"] = "rejected"
    elif action == "unschedule":
        fields["status"] = "draft"
    elif action == "now":
        fields.update(status="approved", scheduled_at=db.now_utc(), attempts=0, error=None)
    db.update_post(post_id, **fields)
    if action == "now":
        from .scheduler import publish_due
        publish_due()
    return redirect(request.referrer or url_for("index"))


@app.post("/approve-all")
def approve_all():
    with db.connect() as c:
        c.execute("UPDATE posts SET status='approved', auto_approved=0 WHERE status='draft'")
    return redirect(url_for("index", tab="scheduled", msg="All drafts approved and scheduled."))


@app.post("/generate")
def generate():
    from .scheduler import ai_available
    if not ai_available():
        return redirect(url_for("manual"))  # no API key -> free route via the Claude app
    try:
        n = planner.plan_week(load_brand())
        msg = f"Drafted {n} new posts." if n else "All upcoming slots already have posts."
    except ContentAIError as e:
        msg = f"AI error: {e}"
    return redirect(url_for("index", msg=msg))


@app.route("/manual", methods=["GET", "POST"])
def manual():
    """Free route: copy a prompt into the Claude app, paste the reply back here."""
    brand, error, reply = load_brand(), None, ""
    if request.method == "POST":
        reply = request.form.get("reply", "")
        try:
            n = planner.import_reply(brand, reply)
            return redirect(url_for("index", msg=f"Imported {n} draft posts from Claude. Review and approve them below."))
        except ContentAIError as e:
            error = str(e)
    return render_template_string(MANUAL_TEMPLATE, prompt=planner.week_prompt(brand), error=error,
                                  reply=reply, brand=brand)


@app.post("/refresh-metrics")
def refresh():
    n = analytics.refresh_metrics()
    return redirect(url_for("index", tab="published", msg=f"Updated stats for {n} posts."))


TEMPLATE = """<!doctype html><html><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Social Autopilot</title>
<style>
:root{--bg:#f6f7fb;--card:#fff;--ink:#1d2433;--mute:#6b7385;--line:#e3e6ee;--acc:#3a5bd9;--ok:#1f9d55;--bad:#d64545}
*{box-sizing:border-box}body{margin:0;font:15px/1.5 system-ui,-apple-system,Segoe UI,sans-serif;background:var(--bg);color:var(--ink)}
header{background:#1F2A44;color:#fff;padding:18px 24px}header h1{margin:0;font-size:20px}
.wrap{max-width:1100px;margin:0 auto;padding:20px 16px}
.kpis{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:12px;margin-bottom:16px}
.kpi{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:12px 14px}
.kpi b{display:block;font-size:22px}.kpi span{color:var(--mute);font-size:13px}
nav{display:flex;gap:6px;flex-wrap:wrap;margin:12px 0}nav a{padding:7px 14px;border-radius:20px;text-decoration:none;color:var(--ink);background:#e8ebf3}
nav a.on{background:var(--acc);color:#fff}
.bar{display:flex;gap:8px;flex-wrap:wrap;align-items:center;margin-bottom:14px}
button{border:0;border-radius:8px;padding:8px 14px;font:inherit;cursor:pointer;background:#e8ebf3}
button.primary{background:var(--acc);color:#fff}button.ok{background:var(--ok);color:#fff}button.bad{background:#fbe9e9;color:var(--bad)}
.card{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:14px;margin-bottom:14px;display:grid;grid-template-columns:280px 1fr;gap:16px}
.slides{display:flex;gap:8px;overflow-x:auto;scroll-snap-type:x mandatory;border-radius:8px}
.slides a{flex:0 0 100%;scroll-snap-align:start}.slides img{width:100%;display:block;border-radius:8px;border:1px solid var(--line)}
@media(max-width:640px){.card{grid-template-columns:1fr}.slides{max-width:300px}}
textarea{width:100%;min-height:170px;font:inherit;padding:10px;border:1px solid var(--line);border-radius:8px}
input[type=datetime-local]{font:inherit;padding:6px;border:1px solid var(--line);border-radius:8px}
.tag{display:inline-block;font-size:12px;padding:2px 8px;border-radius:10px;background:#eef1fb;color:var(--acc);margin-right:4px}
.p-instagram{background:#fde8f1;color:#b0336a}.p-facebook{background:#e7f0ff;color:#1b5fd1}.p-linkedin{background:#e3f1f8;color:#0a66c2}
.msg{background:#fff8e1;border:1px solid #f4d77b;padding:10px 14px;border-radius:8px;margin-bottom:12px}
.err{color:var(--bad);font-size:13px}.mute{color:var(--mute);font-size:13px}
.stats span{margin-right:12px}code{background:#eef1fb;padding:2px 6px;border-radius:6px}
</style></head><body>
<header><h1>Social Autopilot — {{ brand.business.name }}</h1></header>
<div class="wrap">
{% if message %}<div class="msg">{{ message }}</div>{% endif %}
{% if dry %}<div class="msg"><b>Dry-run mode:</b> nothing is really posted. Set <code>DRY_RUN=false</code> in .env when you're ready to go live.</div>{% endif %}
<div class="kpis">
  <div class="kpi"><b>{{ totals.pending }}</b><span>Waiting for approval</span></div>
  <div class="kpi"><b>{{ totals.scheduled }}</b><span>Scheduled</span></div>
  <div class="kpi"><b>{{ totals.published.values()|sum }}</b><span>Published</span></div>
  <div class="kpi"><b>{{ totals.clicks.values()|sum }}</b><span>Link clicks (traffic)</span></div>
</div>
<p class="mute">Connected:
{% for k, v in connected.items() %}<span class="tag p-{{k}}">{{ k }} {{ '✓' if v else '✗ not set up' }}</span>{% endfor %}
&nbsp; Instagram bio link: <code>{{ bio_link }}</code></p>
<nav>
{% for t, label in [('pending','To approve'),('scheduled','Scheduled'),('published','Published'),('failed','Failed')] %}
<a href="?tab={{t}}" class="{{ 'on' if tab==t }}">{{ label }}</a>{% endfor %}
</nav>
<div class="bar">
  <form method="post" action="/generate"><button class="primary">✨ Draft new posts with AI</button></form>
  <a href="/manual"><button type="button">Free: draft with the Claude app</button></a>
  {% if tab=='pending' and posts %}<form method="post" action="/approve-all"><button class="ok">Approve all {{ posts|length }}</button></form>{% endif %}
  {% if tab=='published' %}<form method="post" action="/refresh-metrics"><button>↻ Refresh stats</button></form>{% endif %}
</div>
{% if tab=='pending' and posts %}<p class="mute">{% if auto_hours %}Drafts you don't review are approved automatically {{ auto_hours }} hours before they go out. You can still edit or pull them back from <b>Scheduled</b> until then.{% else %}Auto-approve is off: drafts only go out when you approve them.{% endif %}</p>{% endif %}
{% if not posts %}<p class="mute">Nothing here yet.</p>{% endif %}
{% for p in posts %}
<form class="card" method="post" action="/post/{{ p.id }}/save">
  <div>{% set slides = (p.image_path or '').split(',') | select | list %}
    <div class="slides">{% for f in slides %}<a href="/media/{{ f }}" target="_blank"><img src="/media/{{ f }}" alt="{{ p.alt_text if loop.first else '' }}" loading="lazy"></a>{% endfor %}</div>
    {% if slides|length > 1 %}<p class="mute">{{ slides|length }} slides — scroll sideways ›</p>{% endif %}</div>
  <div>
    <div><span class="tag p-{{ p.platform }}">{{ p.platform }}</span><span class="tag">{{ p.pillar }}</span>{% if p.auto_approved %}<span class="tag" title="Approved automatically because it wasn't reviewed in time">auto-approved</span>{% endif %}
      <span class="mute">{{ p.topic }}</span></div>
    {% if tab in ('pending','scheduled','failed') %}
      <textarea name="body">{{ p.body }}</textarea>
      <div class="bar" style="margin-top:8px">
        <input type="datetime-local" name="scheduled_at" value="{{ p.scheduled_at|local_input }}">
        {% if tab!='scheduled' %}<button class="ok" name="action" value="approve">Approve & schedule</button>{% endif %}
        <button name="action" value="save">Save</button>
        <button name="action" value="now">Post now</button>
        {% if tab=='scheduled' %}<button name="action" value="unschedule">Back to drafts</button>{% endif %}
        <button class="bad" name="action" value="reject">Reject</button>
      </div>
      {% if p.link_slug %}<p class="mute">Tracked link: <code>{{ short_url(p.link_slug) }}</code></p>{% endif %}
      {% if p.error %}<p class="err">Last error: {{ p.error }}</p>{% endif %}
    {% else %}
      <p style="white-space:pre-wrap">{{ p.body }}</p>
      {% set s = stats.get(p.id) %}
      <p class="stats mute">Published {{ p.published_at|local }} ·
      {% if s %}<span>❤ {{ s.likes }}</span><span>💬 {{ s.comments }}</span><span>↗ {{ s.shares }}</span>
      <span>🔖 {{ s.saves }}</span><span>👁 {{ s.reach }}</span><span>🔗 {{ s.clicks }} clicks</span><b>score {{ s.score }}</b>{% endif %}</p>
    {% endif %}
    {% if tab=='pending' or tab=='scheduled' %}<p class="mute">Goes out: {{ p.scheduled_at|local }}
      {% if tab=='pending' and auto_at(p) %} · <b>Auto-approves {{ auto_at(p) }}</b> if you don't review it{% endif %}</p>{% endif %}
  </div>
</form>
{% endfor %}
</div></body></html>"""


MANUAL_TEMPLATE = """<!doctype html><html><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Draft with Claude app</title>
<style>
body{margin:0;font:15px/1.55 system-ui,-apple-system,Segoe UI,sans-serif;background:#f6f7fb;color:#1d2433}
header{background:#1F2A44;color:#fff;padding:18px 24px}header h1{margin:0;font-size:20px}header a{color:#cfd8ff}
.wrap{max-width:900px;margin:0 auto;padding:20px 16px}
ol li{margin-bottom:6px}textarea{width:100%;box-sizing:border-box;font:13px/1.4 ui-monospace,monospace;padding:10px;border:1px solid #e3e6ee;border-radius:8px}
#prompt{height:180px;background:#fff}#reply{height:260px}
button{border:0;border-radius:8px;padding:9px 16px;font:inherit;cursor:pointer;background:#3a5bd9;color:#fff;margin:8px 8px 0 0}
.err{background:#fbe9e9;color:#a12b2b;padding:10px 14px;border-radius:8px}.box{background:#fff;border:1px solid #e3e6ee;border-radius:12px;padding:16px;margin:14px 0}
</style></head><body>
<header><h1>Draft this week's posts for free</h1><a href="/">← back to dashboard</a></header>
<div class="wrap">
{% if not prompt %}<p>All upcoming posting slots already have drafts. Nothing to write right now.</p>{% else %}
<ol>
  <li>Copy the prompt below.</li>
  <li>Open the Claude app (claude.ai) and start a <b>new chat</b>. Paste it and send.</li>
  <li>Copy Claude's whole reply (the block of text starting with <code>{</code>) and paste it in step 4.</li>
</ol>
<div class="box"><b>1. Prompt</b>
<textarea id="prompt" readonly>{{ prompt }}</textarea>
<button onclick="navigator.clipboard.writeText(document.getElementById('prompt').value);this.textContent='Copied ✓'">Copy prompt</button></div>
<form class="box" method="post"><b>4. Paste Claude's reply</b>
{% if error %}<p class="err">{{ error }}</p>{% endif %}
<textarea id="reply" name="reply" placeholder='{"ideas": [ ... ]}'>{{ reply }}</textarea>
<button>Create my drafts</button></form>
{% endif %}
</div></body></html>"""

# Social Autopilot

An AI system that plans, writes, designs, schedules and publishes your social posts on **Instagram, Facebook and LinkedIn**. It tracks which posts bring traffic and leads, and uses that data to make the next week's posts better. Nothing goes out until you approve it.

![Dashboard](docs/dashboard.png)

## How it works

```
 brand.yaml ──► AI strategist (Claude) ──► branded graphic ──► DRAFTS
 (your offer,     • picks pillar mix        (1080×1350)          │
  audience,       • hook-first copy                          you approve
  voice, links)   • native per platform                    in the dashboard
       ▲                                                          │
       │                                                          ▼
  performance ◄── analytics ◄── likes/comments/saves/reach ◄── PUBLISHER
  summary fed      (score per    + tracked link clicks        (posts at the
  back to the AI    post/pillar)    (/go/xyz → UTM link)        scheduled time)
```

1. **Plan.** For every posting day in your schedule, the AI picks a content pillar (value, story, proof or offer, weighted the way you set them). It writes one idea and adapts it for each platform:
   - **Instagram:** caption plus hashtags, with "link in bio" CTAs, because links in Instagram captions can't be clicked.
   - **Facebook:** a short, conversational post that invites comments.
   - **LinkedIn:** a longer post built around a lesson or opinion.
2. **Design.** Each idea becomes a swipeable carousel in your template. The cover slide has your handle, a category label, a big headline, a subtitle and a hook. Up to 8 numbered point slides follow, each with a progress bar, and a closing slide ends with a call to action. Each platform gets its native carousel format:
   - Instagram: a carousel of up to 10 slides.
   - Facebook: a multi-photo post.
   - LinkedIn: a PDF document post, which shows as a swipeable carousel.
3. **Track.** Every link in a post becomes a tracked short link (`/go/abc123`). It redirects to your booking page or free guide with UTM tags, so you can see which post brought each click, both here and in Google Analytics. Your Instagram bio link is `/go/bio`, so those clicks are counted too.
4. **Approve.** Drafts wait in the dashboard. If you don't review a draft, it is **auto-approved 24 hours before it goes out**. Until it publishes, you can still edit it or pull it back from the Scheduled tab. Two safety rules apply:
   - A brand-new draft always gets at least 6 hours before it can be auto-approved.
   - A draft whose posting time has already passed is never posted late.

   Change the timing with `AUTO_APPROVE_HOURS`, or set it to `0` to turn auto-approve off.

   In the dashboard, you can edit the text or time, approve or reject each post, or use **Approve all**.
5. **Publish.** Approved posts go out at the scheduled time. A failed post is retried 3 times.
6. **Learn.** Every 6 hours the system pulls likes, comments, shares, saves and reach. It scores each post, weighting clicks and saves above likes. When there are fewer than 3 days of posts left in the queue, it drafts the next week using what worked.

## Quick start (5 minutes, nothing gets posted)

```bash
cd social-autopilot
python3 -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env          # optional: add ANTHROPIC_API_KEY for fully automatic drafting
```

1. Edit **`config/brand.yaml`**. Replace every `TODO` first; the AI won't run until you do. Then fill in your business, offer, audience, real results/testimonials, links, colours and posting times. This file is the most important part: the more specific it is, the better the posts.
2. Run `python -m autopilot run` and open http://localhost:8000.
3. Click **Draft new posts with AI** and review what it writes.

`DRY_RUN=true` is the default, so no posts are published. Each "publish" is only written to the log.

To try it without an API key, use `AUTOPILOT_FAKE_AI=1 python -m autopilot run`. This fills the dashboard with sample posts instead of AI-written ones.

## Free route: no API key needed

You can use your normal Claude subscription to write the posts instead of paying for an API key:

1. In the dashboard, click **Free: draft with the Claude app**.
2. Click **Copy prompt**. Paste it into a new chat at claude.ai and send it.
3. Copy Claude's whole reply, paste it into the box, and click **Create my drafts**.

The app then makes the carousels, captions and tracked links exactly as the paid route does. It takes about 2 minutes a week. The difference is that drafting isn't automatic: when the queue runs low, you do these three steps yourself. Publishing, tracking and stats still run automatically.

On the command line, `python -m autopilot prompt` prints the prompt and `python -m autopilot import reply.json` imports the reply.

`examples/first_week.json` holds the first week written this way (29 Nov – 3 Dec 2026). Import it while those dates are still upcoming.

## Going live

### 1. Put it online
Instagram downloads images from your server, and tracked links must work for your followers, so the app needs a public **https** address. Any small host will do, for example Railway, Render, Fly.io or a $5 VPS. A `Dockerfile` is included. On the host, set the values from `.env` as environment variables:
- `PUBLIC_BASE_URL=https://your-app-address`
- `DASHBOARD_PASSWORD=something-strong`. **Required.** It protects the dashboard. Your followers can still use `/go/` links and `/media/` images.
- Keep the `data/` folder on a persistent disk or volume. It holds your database and images.

### 2. Connect Facebook + Instagram (Meta)
Requirements: a **Facebook Page**, and an **Instagram Business or Creator account** linked to that Page.
1. Create an app at https://developers.facebook.com, choosing the "Business" type.
2. Add the **Instagram Graph API** (Instagram API with Facebook Login) and **Facebook Login for Business** products.
3. In the Graph API Explorer, generate a User token with these permissions: `pages_show_list`, `pages_read_engagement`, `pages_manage_posts`, `instagram_basic`, `instagram_content_publish`, `instagram_manage_insights`, `read_insights`.
4. Exchange it for a long-lived token. Then call `GET /me/accounts` to get your **Page ID** and **Page access token** (Page tokens made from a long-lived user token don't expire).
5. Call `GET /{page-id}?fields=instagram_business_account` to get your **IG_USER_ID**.
6. Fill in `META_PAGE_ID`, `META_PAGE_ACCESS_TOKEN` and `IG_USER_ID`.

Because the app posts to your own accounts as their admin, you can use it in Development mode. You don't need App Review.

### 3. Connect LinkedIn
1. Create an app at https://www.linkedin.com/developers and add the **Share on LinkedIn** product. To post as a company page, also add **Community Management API**.
2. Generate an OAuth token in the app's token generator:
   - Personal profile: scopes `openid profile w_member_social`
   - Company page: scope `w_organization_social`
3. Set `LINKEDIN_AUTHOR_URN`:
   - Personal profile: `urn:li:person:<id>`. Your id is the `sub` value from `GET https://api.linkedin.com/v2/userinfo`.
   - Company page: `urn:li:organization:<id>`. The number is in your page admin URL.
4. Set `LINKEDIN_ACCESS_TOKEN`. LinkedIn tokens last 60 days, so put a renewal reminder in your calendar.

### 4. Flip the switch
Run `python -m autopilot check`. It should show all three platforms as connected. Then set `DRY_RUN=false` and restart.

## Your brand style
All style settings live in `config/brand.yaml`:
- **`design`** sets the slide colours (hex codes) and the four font weights. The defaults match the @theteaching.lab template: light grey background, red accent, Montserrat.
- **`style_examples`** holds sample carousels the AI copies for rhythm and tone. Add your best performers here over time; the AI matches their style but never repeats their topics.
- **`voice`** and **`avoid`** set how captions and slides sound.

The slides are drawn when the posts are drafted. After you change the style, reject the existing drafts and draft again.

## Weekly routine (about 10 minutes)
- The system drafts the next week by itself when the queue runs low. You can also click **Draft new posts**.
- Read the drafts, edit anything that doesn't sound like you, and approve.
- Check **Published** to see which posts got clicks and saves. The AI already takes this into account.
- Reply to comments yourself. This system deliberately doesn't auto-reply: replies from you build trust and are where sales conversations start.

## Commands
| Command | What it does |
|---|---|
| `python -m autopilot run` | Dashboard + autopilot loop (normal use) |
| `python -m autopilot plan` | Draft the upcoming week now |
| `python -m autopilot publish` | Publish approved posts that are due |
| `python -m autopilot metrics` | Pull fresh engagement numbers |
| `python -m autopilot check` | Show what's connected |
| `python -m pytest tests` | Run the offline end-to-end test |

## Costs
- **AI:** free if you use the Claude app route above. With an API key, a week of drafts costs well under $1. Set `ai.effort` to `medium` in `brand.yaml` to make it cheaper.
- **Meta and LinkedIn APIs:** free.
- **Hosting:** roughly $0–7/month.

## Guardrails built in
- Nothing is posted without approval, and dry-run is on by default.
- The AI is told never to invent testimonials, numbers or guaranteed-results claims, and to use only the proof you list in `brand.yaml`.
- If the AI declines a request, it fails clearly instead of producing a blank post.

## Project layout
```
config/brand.yaml          your brand brief + schedule (edit this)
autopilot/ai.py            Claude strategist/copywriter (structured JSON output)
autopilot/planner.py       schedule → slots → drafts, graphics, tracked links
autopilot/images.py        carousel slide renderer (cover / numbered points / closing)
config/fonts/              Montserrat (SIL Open Font License, see OFL.txt)
autopilot/links.py         /go/ short links with UTM tags + click counting
autopilot/publishers/      facebook.py, instagram.py, linkedin.py
autopilot/analytics.py     metrics, scoring, feedback summary for the AI
autopilot/scheduler.py     publishing loop, retries, auto-refill
autopilot/web.py           approval dashboard
```

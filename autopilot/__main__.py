"""Command line:  python -m autopilot <command>

  run        Start the dashboard + autopilot scheduler (the normal way to run it)
  plan       Draft the next week of posts now (they wait for approval)
  publish    Publish any approved posts that are due
  prompt     Free route: print the prompt to paste into the Claude app
  import F   Free route: import Claude's reply saved in file F as drafts
  metrics    Pull the latest likes/comments/reach from each platform
  check      Show which platforms are connected
"""
from __future__ import annotations

import logging
import sys
import threading

from . import analytics, db, planner, scheduler
from .config import dry_run, env, load_brand, public_base_url


def main(argv: list[str]) -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    db.init_db()
    cmd = argv[1] if len(argv) > 1 else "run"

    if cmd == "plan":
        print(f"Drafted {planner.plan_week(load_brand())} posts. Approve them in the dashboard.")
    elif cmd == "prompt":
        print(planner.week_prompt(load_brand()) or "All upcoming slots already have posts.")
    elif cmd == "import" and len(argv) > 2:
        with open(argv[2], encoding="utf-8") as f:
            print(f"Imported {planner.import_reply(load_brand(), f.read())} draft posts.")
    elif cmd == "publish":
        print(f"Published {scheduler.publish_due()} posts.")
    elif cmd == "metrics":
        print(f"Updated {analytics.refresh_metrics()} posts.")
    elif cmd == "check":
        from .publishers import PUBLISHERS
        print(f"Dry run: {dry_run()}   Public URL: {public_base_url()}")
        print(f"Claude API key: {'set' if env('ANTHROPIC_API_KEY') else 'MISSING'}")
        for name, p in PUBLISHERS.items():
            print(f"  {name:10s} {'connected' if p.configured() else 'not set up: ' + ', '.join(p.required_env)}")
    elif cmd == "run":
        from .web import app
        threading.Thread(target=scheduler.run_forever, daemon=True).start()
        port = int(env("PORT", "8000"))
        print(f"Dashboard: http://localhost:{port}")
        app.run(host="0.0.0.0", port=port)
    else:
        print(__doc__)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))

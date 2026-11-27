"""Loads the brand brief (config/brand.yaml) and secrets (.env / environment)."""
from __future__ import annotations

import os
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.environ.get("AUTOPILOT_DATA_DIR", ROOT / "data"))
MEDIA_DIR = DATA_DIR / "media"
DB_PATH = DATA_DIR / "autopilot.db"
BRAND_PATH = Path(os.environ.get("AUTOPILOT_BRAND", ROOT / "config" / "brand.yaml"))

PLATFORMS = ("instagram", "facebook", "linkedin")


def _load_dotenv() -> None:
    """Minimal .env loader (KEY=VALUE lines) so no extra dependency is needed."""
    env_file = ROOT / ".env"
    if not env_file.exists():
        return
    for line in env_file.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


_load_dotenv()


def env(name: str, default: str = "") -> str:
    return os.environ.get(name, default).strip()


def load_brand() -> dict:
    with open(BRAND_PATH, encoding="utf-8") as f:
        return yaml.safe_load(f)


def public_base_url() -> str:
    return env("PUBLIC_BASE_URL", "http://localhost:8000").rstrip("/")


def dry_run() -> bool:
    """When true, nothing is actually posted — publishers just log."""
    return env("DRY_RUN", "true").lower() in ("1", "true", "yes")


MEDIA_DIR.mkdir(parents=True, exist_ok=True)

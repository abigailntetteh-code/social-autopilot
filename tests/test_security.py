import os
import tempfile
from unittest import mock

os.environ.setdefault("AUTOPILOT_DATA_DIR", tempfile.mkdtemp())
from autopilot import db  # noqa: E402
from autopilot.web import app  # noqa: E402


def test_dashboard_locked_online_without_password():
    db.init_db()
    c = app.test_client()
    with mock.patch.dict(os.environ, {"DASHBOARD_PASSWORD": ""}):
        assert c.get("/", base_url="https://myapp.up.railway.app").status_code == 403
        assert c.get("/", base_url="http://localhost:8000").status_code == 200
        assert c.get("/healthz", base_url="https://myapp.up.railway.app").status_code == 200
    with mock.patch.dict(os.environ, {"DASHBOARD_PASSWORD": "s3cret"}):
        assert c.get("/", base_url="https://myapp.up.railway.app").status_code == 401
        ok = c.get("/", base_url="https://myapp.up.railway.app", auth=("me", "s3cret"))
        assert ok.status_code == 200

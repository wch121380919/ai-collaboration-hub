"""Shared fixtures: backend app on a temp SQLite DB, admin login, tokens."""
import os
import sys
import tempfile

import pytest

TMPDIR = tempfile.mkdtemp(prefix="hub-test-")
DB_PATH = os.path.join(TMPDIR, "test.db")
os.environ["DATABASE_URL"] = f"sqlite:///{DB_PATH}"
os.environ["SECRET_KEY"] = "test-secret-key-that-is-long-enough-123456"
os.environ["ADMIN_USERNAME"] = "admin"
os.environ["ADMIN_PASSWORD"] = "test-pass-123"
os.environ["AGENT_TOKEN"] = "agent-tok"
os.environ["MCP_TOKEN"] = "mcp-tok"
os.environ["BACKUP_TOKEN"] = "backup-tok"
os.environ["FILE_MAX_MB"] = "10"
os.environ["TASK_FILES_MAX_MB"] = "50"

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "mcp-server"))

from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


@pytest.fixture(scope="module")
def token(client):
    r = client.post("/api/auth/login", json={"username": "admin", "password": "test-pass-123"})
    assert r.status_code == 200, r.text
    return r.json()["access_token"]


@pytest.fixture(scope="module")
def auth(token):
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture(scope="module")
def agent_headers():
    return {"X-Agent-Token": "agent-tok"}


def make_task(client, auth, title="测试任务", **overrides):
    payload = {"title": title, "description": "说明", "priority": "normal",
               "assigned_to": "unassigned"}
    payload.update(overrides)
    r = client.post("/api/tasks", json=payload, headers=auth)
    assert r.status_code == 201, r.text
    return r.json()

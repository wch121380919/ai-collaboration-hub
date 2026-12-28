"""Backend API tests: auth, tasks, lifecycle, messages, artifacts, agent, admin."""
import io

from conftest import make_task


def test_healthz(client):
    assert client.get("/healthz").json()["ok"] is True


def test_login_wrong_password(client):
    r = client.post("/api/auth/login", json={"username": "admin", "password": "nope"})
    assert r.status_code == 401


def test_login_ok_and_me(client, token):
    r = client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 200
    assert r.json()["username"] == "admin"


def test_no_token_is_401(client):
    assert client.get("/api/tasks").status_code == 401


def test_task_crud(client, auth):
    t = make_task(client, auth, title="CRUD 任务")
    tid = t["task_id"]
    r = client.get(f"/api/tasks/{tid}", headers=auth)
    assert r.status_code == 200 and r.json()["title"] == "CRUD 任务"
    r = client.patch(f"/api/tasks/{tid}", json={"priority": "high"}, headers=auth)
    assert r.status_code == 200 and r.json()["priority"] == "high"
    r = client.get("/api/tasks?status=pending", headers=auth)
    assert any(x["task_id"] == tid for x in r.json())


def test_illegal_transition_rejected(client, auth):
    t = make_task(client, auth, title="非法流转")
    r = client.patch(f"/api/tasks/{t['task_id']}", json={"status": "completed"}, headers=auth)
    assert r.status_code == 400  # pending -> completed is not allowed


def test_claim_pause_resume_cancel_retry(client, auth):
    t = make_task(client, auth, title="生命周期")
    tid = t["task_id"]
    r = client.post(f"/api/tasks/{tid}/claim", json={"claimed_by": "muse"}, headers=auth)
    assert r.status_code == 200 and r.json()["status"] == "claimed"
    # second claim must fail (no double-claim)
    r = client.post(f"/api/tasks/{tid}/claim", json={"claimed_by": "gpt"}, headers=auth)
    assert r.status_code == 409
    # pause blocks claim-like pickup; resume clears it
    r = client.post(f"/api/tasks/{tid}/pause", headers=auth)
    assert r.status_code == 200 and r.json()["paused"] is True
    r = client.post(f"/api/tasks/{tid}/resume", headers=auth)
    assert r.status_code == 200 and r.json()["paused"] is False
    # cancel -> failed, then retry -> pending
    r = client.post(f"/api/tasks/{tid}/cancel", headers=auth)
    assert r.status_code == 200 and r.json()["status"] == "failed"
    r = client.post(f"/api/tasks/{tid}/retry", headers=auth)
    assert r.status_code == 200 and r.json()["status"] == "pending"


def test_handoff_and_messages(client, auth):
    t = make_task(client, auth, title="交接测试")
    tid = t["task_id"]
    r = client.post(f"/api/tasks/{tid}/messages",
                    json={"author": "user", "body": "你好", "kind": "message"}, headers=auth)
    assert r.status_code == 201
    r = client.post(f"/api/tasks/{tid}/handoff", json={"to": "gpt", "note": "请 GPT 写脚本"},
                    headers=auth)
    assert r.status_code == 200
    assert r.json()["status"] == "waiting_gpt"
    assert r.json()["assigned_to"] == "gpt"
    r = client.get(f"/api/tasks/{tid}/messages", headers=auth)
    assert len(r.json()) == 2  # message + handoff note
    r = client.get(f"/api/tasks/{tid}", headers=auth)
    assert len(r.json()["conversation_history"]) == 2


def test_artifacts_upload_download_and_type_block(client, auth):
    t = make_task(client, auth, title="文件测试")
    tid = t["task_id"]
    files = {"file": ("notes.md", io.BytesIO("hello hub".encode()), "text/markdown")}
    r = client.post(f"/api/tasks/{tid}/artifacts", headers=auth,
                    data={"kind": "reference", "uploaded_by": "user"}, files=files)
    assert r.status_code == 201, r.text
    art = r.json()
    assert art["filename"] == "notes.md" and art["size"] == 9
    r = client.get(f"/api/tasks/{tid}/artifacts/{art['id']}/download", headers=auth)
    assert r.status_code == 200 and r.content == b"hello hub"
    assert r.headers["X-SHA256"] == art["sha256"]
    # executable must be rejected
    files = {"file": ("evil.exe", io.BytesIO(b"MZ"), "application/octet-stream")}
    r = client.post(f"/api/tasks/{tid}/artifacts", headers=auth,
                    data={"kind": "reference", "uploaded_by": "user"}, files=files)
    assert r.status_code == 400
    # path traversal in filename must be neutralised
    files = {"file": ("../../etc.md", io.BytesIO(b"x"), "text/markdown")}
    r = client.post(f"/api/tasks/{tid}/artifacts", headers=auth,
                    data={"kind": "reference", "uploaded_by": "user"}, files=files)
    assert r.status_code == 201
    assert "/" not in r.json()["filename"]


def test_agent_next_task_and_heartbeat(client, auth, agent_headers):
    make_task(client, auth, title="给小七的任务", assigned_to="muse")
    r = client.get("/api/agent/next-task", headers=agent_headers)
    assert r.status_code == 200
    assert r.json()["task"] is not None
    assert r.json()["task"]["assigned_to"] in ("muse", "unassigned")
    r = client.post("/api/agent/heartbeat",
                    json={"agent_id": "muse-agent-local", "status": "online"},
                    headers=agent_headers)
    assert r.status_code == 200
    # wrong agent token is rejected
    r = client.get("/api/agent/next-task", headers={"X-Agent-Token": "wrong"})
    assert r.status_code == 401


def test_admin_status_and_backup(client, auth):
    r = client.get("/api/admin/status", headers=auth)
    assert r.status_code == 200
    assert r.json()["tasks_total"] >= 1
    r = client.post("/api/admin/backup", headers={"X-Backup-Token": "backup-tok"})
    assert r.status_code == 200
    assert len(r.content) > 1000  # sqlite copy
    # backup without any credential is rejected
    assert client.post("/api/admin/backup").status_code == 401


def test_oauth_metadata_lists_s256(client):
    r = client.get("/.well-known/oauth-authorization-server")
    assert r.status_code == 200
    assert "S256" in r.json()["code_challenge_methods_supported"]


def test_websocket_receives_task_event(client, auth):
    with client.websocket_connect(f"/ws/notifications?token={auth['Authorization'][7:]}") as ws:
        make_task(client, auth, title="WS 测试")
        msg = ws.receive_json()
        assert msg["event"] == "task.created"
        assert msg["task_id"]

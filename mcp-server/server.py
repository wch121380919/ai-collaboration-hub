"""MCP server (Streamable HTTP) for the collaboration hub.

Exposes exactly the 7 tools from the handoff (section 5). The server is a
thin, authenticated proxy over the hub backend API:

- ChatGPT authenticates with an OAuth 2.1 access token (issued by the
  backend's /oauth/* endpoints). The token is validated on every call via
  the backend's RFC 7662 introspection endpoint.
- The MCP server itself authenticates to the backend with the MCP_TOKEN
  service credential. It never runs shell commands, never reads arbitrary
  disk files, and never touches the user's computer.

Transport: JSON-RPC 2.0 over HTTP POST /mcp (MCP Streamable HTTP).
GET /mcp returns 405 (no server-initiated SSE stream in V1.0, which the
spec permits). Protocol version: 2025-06-18.
"""
import json
import os
import secrets
import time

import httpx
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

def _public_url(env_url: str, env_host: str, default: str) -> str:
    url = os.environ.get(env_url, "")
    if url:
        return url.rstrip("/")
    host = os.environ.get(env_host, "")
    if host:
        return "https://" + host
    return default


BACKEND_URL = _public_url("BACKEND_URL", "BACKEND_HOST", "http://localhost:8000")
MCP_TOKEN = os.environ.get("MCP_TOKEN", "")
BACKEND_PUBLIC_URL = _public_url("BACKEND_PUBLIC_URL", "BACKEND_HOST", BACKEND_URL)
MCP_PUBLIC_URL = _public_url("MCP_PUBLIC_URL", "MCP_HOST", "http://localhost:8001")

PROTOCOL_VERSION = "2025-06-18"
TEXT_FILE_EXTS = {".md", ".txt", ".json", ".csv", ".log", ".yaml", ".yml"}
TEXT_MAX_BYTES = 20_000

app = FastAPI(title="AI Collaboration Hub — MCP Server", version="1.0.0")

_sessions: dict[str, float] = {}


# ---------------------------------------------------------------- backend --
def _headers() -> dict:
    return {"Authorization": f"Bearer {MCP_TOKEN}"}


def _backend(method: str, path: str, **kwargs) -> httpx.Response:
    # trust_env=False: this VM sets proxy env vars whose no_proxy list
    # contains bracketed IPv6 literals that httpx cannot parse
    # ("Invalid port: ':1]'"). The backend is reached directly; no proxy
    # is ever needed for server-to-server calls.
    with httpx.Client(base_url=BACKEND_URL, timeout=30, trust_env=False) as client:
        return client.request(method, path, headers=_headers(), **kwargs)


def _ok(data) -> dict:
    return {"type": "text", "text": json.dumps(data, ensure_ascii=False, default=str)}


def _err(message: str) -> dict:
    return {"type": "text", "text": json.dumps({"error": message}, ensure_ascii=False)}


# ------------------------------------------------------------------ tools --
TOOLS = [
    {
        "name": "list_tasks",
        "description": "List tasks in the collaboration hub, optionally filtered by status or assignee.",
        "inputSchema": {"type": "object", "properties": {
            "status": {"type": "string", "description": "pending|claimed|working|waiting_gpt|waiting_muse|review|completed|failed"},
            "assigned_to": {"type": "string", "description": "muse|gpt|user|unassigned"},
            "limit": {"type": "integer", "default": 20},
        }},
    },
    {
        "name": "get_task",
        "description": "Read the full context of one task: fields, status, messages and artifact list.",
        "inputSchema": {"type": "object", "properties": {
            "task_id": {"type": "string"},
        }, "required": ["task_id"]},
    },
    {
        "name": "get_task_files",
        "description": "Get the reference files of a task. Text files are returned inline (truncated); binary files return metadata only and must be opened in the hub web UI.",
        "inputSchema": {"type": "object", "properties": {
            "task_id": {"type": "string"},
        }, "required": ["task_id"]},
    },
    {
        "name": "post_message",
        "description": "Post an analysis or communication message from GPT into a task.",
        "inputSchema": {"type": "object", "properties": {
            "task_id": {"type": "string"},
            "body": {"type": "string"},
        }, "required": ["task_id", "body"]},
    },
    {
        "name": "submit_gpt_result",
        "description": "Submit GPT's output for a task. The text is saved as a result artifact and the task moves to review for the user.",
        "inputSchema": {"type": "object", "properties": {
            "task_id": {"type": "string"},
            "filename": {"type": "string", "description": "e.g. gpt-result.md"},
            "content": {"type": "string", "description": "The full text output from GPT."},
        }, "required": ["task_id", "filename", "content"]},
    },
    {
        "name": "request_muse_execution",
        "description": "Hand the task to Muse for execution of the next stage.",
        "inputSchema": {"type": "object", "properties": {
            "task_id": {"type": "string"},
            "note": {"type": "string", "description": "What Muse should do next."},
        }, "required": ["task_id"]},
    },
    {
        "name": "get_task_status",
        "description": "Query the progress/status of one task.",
        "inputSchema": {"type": "object", "properties": {
            "task_id": {"type": "string"},
        }, "required": ["task_id"]},
    },
]


def _tool_list_tasks(args: dict) -> dict:
    params = {}
    if args.get("status"):
        params["status"] = args["status"]
    if args.get("assigned_to"):
        params["assigned_to"] = args["assigned_to"]
    params["limit"] = int(args.get("limit") or 20)
    r = _backend("GET", "/api/tasks", params=params)
    if r.status_code != 200:
        return _err(f"backend error {r.status_code}: {r.text[:300]}")
    return _ok({"tasks": r.json()})


def _tool_get_task(args: dict) -> dict:
    task_id = args.get("task_id", "")
    r = _backend("GET", f"/api/tasks/{task_id}")
    if r.status_code != 200:
        return _err(f"task not found ({r.status_code})")
    task = r.json()
    m = _backend("GET", f"/api/tasks/{task_id}/messages")
    task["messages"] = m.json() if m.status_code == 200 else []
    return _ok(task)


def _tool_get_task_files(args: dict) -> dict:
    task_id = args.get("task_id", "")
    r = _backend("GET", f"/api/tasks/{task_id}/artifacts")
    if r.status_code != 200:
        return _err(f"task not found ({r.status_code})")
    out = []
    for art in r.json():
        entry = {"id": art["id"], "filename": art["filename"], "mime": art["mime"],
                 "size": art["size"], "kind": art["kind"], "sha256": art["sha256"]}
        ext = "." + art["filename"].rsplit(".", 1)[-1].lower() if "." in art["filename"] else ""
        if ext in TEXT_FILE_EXTS and art["size"] <= TEXT_MAX_BYTES:
            d = _backend("GET", f"/api/tasks/{task_id}/artifacts/{art['id']}/download")
            if d.status_code == 200:
                entry["content"] = d.text[:TEXT_MAX_BYTES]
        elif ext in TEXT_FILE_EXTS:
            entry["note"] = "file exceeds inline limit; open it in the hub web UI"
        else:
            entry["note"] = "binary file; open or download it in the hub web UI"
        out.append(entry)
    return _ok({"task_id": task_id, "files": out})


def _tool_post_message(args: dict) -> dict:
    r = _backend("POST", f"/api/tasks/{args['task_id']}/messages",
                 json={"author": "gpt", "body": args["body"], "kind": "message"})
    if r.status_code not in (200, 201):
        return _err(f"backend error {r.status_code}: {r.text[:300]}")
    return _ok({"posted": True, "message_id": r.json().get("id")})


def _tool_submit_gpt_result(args: dict) -> dict:
    task_id = args["task_id"]
    # Move the task through the legal lifecycle first: a pending task must
    # be claimed by GPT and marked working before it can go to review.
    cur = _backend("GET", f"/api/tasks/{task_id}")
    if cur.status_code != 200:
        return _err(f"task not found ({cur.status_code})")
    status = cur.json().get("status")
    if status == "pending":
        _backend("POST", f"/api/tasks/{task_id}/claim", json={"claimed_by": "gpt"})
        _backend("PATCH", f"/api/tasks/{task_id}", json={"status": "working"})
    content = args["content"].encode("utf-8")
    files = {"file": (args["filename"], content, "text/markdown")}
    r = _backend("POST", f"/api/tasks/{task_id}/artifacts",
                 data={"kind": "result", "uploaded_by": "gpt"}, files=files)
    if r.status_code not in (200, 201):
        return _err(f"artifact upload failed {r.status_code}: {r.text[:300]}")
    art = r.json()
    _backend("POST", f"/api/tasks/{task_id}/messages",
             json={"author": "gpt", "body": f"GPT 提交了成果：{args['filename']}",
                   "kind": "message"})
    p = _backend("PATCH", f"/api/tasks/{task_id}", json={"status": "review"})
    return _ok({"submitted": True, "artifact_id": art["id"],
                "task_status": p.json().get("status") if p.status_code == 200 else "unknown"})


def _tool_request_muse_execution(args: dict) -> dict:
    r = _backend("POST", f"/api/tasks/{args['task_id']}/handoff",
                 json={"to": "muse", "note": args.get("note", "GPT 请求小七执行下一阶段")})
    if r.status_code != 200:
        return _err(f"handoff failed {r.status_code}: {r.text[:300]}")
    return _ok({"handed_off_to": "muse", "task_status": r.json().get("status")})


def _tool_get_task_status(args: dict) -> dict:
    r = _backend("GET", f"/api/tasks/{args['task_id']}")
    if r.status_code != 200:
        return _err(f"task not found ({r.status_code})")
    t = r.json()
    return _ok({"task_id": t["task_id"], "title": t["title"], "status": t["status"],
                "assigned_to": t["assigned_to"], "paused": t["paused"],
                "updated_at": t["updated_at"]})


_DISPATCH = {
    "list_tasks": _tool_list_tasks,
    "get_task": _tool_get_task,
    "get_task_files": _tool_get_task_files,
    "post_message": _tool_post_message,
    "submit_gpt_result": _tool_submit_gpt_result,
    "request_muse_execution": _tool_request_muse_execution,
    "get_task_status": _tool_get_task_status,
}


# ------------------------------------------------------------------- auth --
def _validate_bearer(token: str) -> bool:
    """Accept an OAuth access token (validated via backend introspection)
    or, for local testing only, the MCP service token itself."""
    if not token:
        return False
    if MCP_TOKEN and token == MCP_TOKEN:
        return True
    try:
        with httpx.Client(base_url=BACKEND_URL, timeout=10, trust_env=False) as client:
            r = client.post("/api/oauth/introspect",
                            headers={"Authorization": f"Bearer {MCP_TOKEN}"},
                            data={"token": token})
        return r.status_code == 200 and r.json().get("active") is True
    except Exception:
        return False


# -------------------------------------------------------------- JSON-RPC ---
def _rpc_error(req_id, code: int, message: str):
    return {"jsonrpc": "2.0", "id": req_id, "error": {"code": code, "message": message}}


def _rpc_result(req_id, result):
    return {"jsonrpc": "2.0", "id": req_id, "result": result}


def _handle_rpc(body: dict):
    method = body.get("method", "")
    req_id = body.get("id")
    params = body.get("params") or {}
    if method == "initialize":
        return _rpc_result(req_id, {
            "protocolVersion": PROTOCOL_VERSION,
            "capabilities": {"tools": {}},
            "serverInfo": {"name": "ai-collaboration-hub-mcp", "version": "1.0.0"},
        })
    if method in ("notifications/initialized", "notifications/cancelled"):
        return None  # notification: no response
    if method == "ping":
        return _rpc_result(req_id, {})
    if method == "tools/list":
        return _rpc_result(req_id, {"tools": TOOLS})
    if method == "tools/call":
        name = params.get("name", "")
        args = params.get("arguments") or {}
        fn = _DISPATCH.get(name)
        if fn is None:
            return _rpc_error(req_id, -32602, f"unknown tool: {name}")
        try:
            content = fn(args)
        except Exception as exc:  # never leak tracebacks to the client
            return _rpc_result(req_id, {"content": [_err(f"tool error: {exc}")],
                                        "isError": True})
        return _rpc_result(req_id, {"content": [content]})
    return _rpc_error(req_id, -32601, f"method not found: {method}")


@app.get("/healthz")
def healthz():
    return {"ok": True, "service": "hub-mcp", "version": "1.0.0"}


@app.get("/.well-known/oauth-protected-resource")
def protected_resource():
    """RFC 9728: tells ChatGPT where the authorization server lives."""
    return {
        "resource": f"{MCP_PUBLIC_URL}/mcp",
        "authorization_servers": [BACKEND_PUBLIC_URL],
    }


@app.get("/mcp")
def mcp_get():
    return JSONResponse(
        {"detail": "this endpoint accepts POST (Streamable HTTP); server-initiated SSE streams are not offered in V1.0"},
        status_code=405,
    )


@app.post("/mcp")
async def mcp_post(request: Request):
    auth = request.headers.get("Authorization", "")
    token = auth.removeprefix("Bearer ").strip() if auth.startswith("Bearer ") else ""
    if not _validate_bearer(token):
        return JSONResponse(
            {"jsonrpc": "2.0", "id": None,
             "error": {"code": -32000, "message": "unauthorized: valid OAuth access token required"}},
            status_code=401,
        )
    session_id = request.headers.get("Mcp-Session-Id") or secrets.token_hex(16)
    _sessions[session_id] = time.time()
    try:
        body = await request.json()
    except Exception:
        return JSONResponse(_rpc_error(None, -32700, "parse error"), status_code=400)
    if isinstance(body, list):  # batch: handle each, return list
        results = [r for r in (_handle_rpc(item) for item in body) if r is not None]
        return JSONResponse(results, headers={"Mcp-Session-Id": session_id})
    result = _handle_rpc(body)
    if result is None:
        return JSONResponse(status_code=202, content={},
                            headers={"Mcp-Session-Id": session_id})
    return JSONResponse(result, headers={"Mcp-Session-Id": session_id})

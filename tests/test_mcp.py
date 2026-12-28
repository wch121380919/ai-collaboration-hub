"""MCP server tests: JSON-RPC over Streamable HTTP, backed by the real API.

The MCP server's backend calls are monkeypatched onto the backend
TestClient so the whole chain runs in-process.
"""
import io
import json

import pytest
from fastapi.testclient import TestClient

import server as mcp
from conftest import make_task


@pytest.fixture(scope="module")
def backend_client(client):
    return client


@pytest.fixture(scope="module")
def mcp_client(backend_client, auth):
    def fake_backend(method, path, **kwargs):
        headers = {"Authorization": "Bearer mcp-tok"}
        if "headers" in kwargs:
            kwargs["headers"] = {**kwargs["headers"], **headers}
        else:
            kwargs["headers"] = headers
        return backend_client.request(method, path, **kwargs)

    mcp._backend = fake_backend
    with TestClient(mcp.app) as c:
        yield c


def _rpc(c, method, params=None, req_id=1, token="mcp-tok"):
    body = {"jsonrpc": "2.0", "id": req_id, "method": method}
    if params is not None:
        body["params"] = params
    return c.post("/mcp", json=body,
                  headers={"Authorization": f"Bearer {token}"})


def test_mcp_requires_auth(mcp_client):
    r = mcp_client.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "ping"})
    assert r.status_code == 401
    r = mcp_client.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "ping"},
                        headers={"Authorization": "Bearer wrong"})
    assert r.status_code == 401


def test_mcp_initialize_and_tools_list(mcp_client):
    r = _rpc(mcp_client, "initialize", {"protocolVersion": "2025-06-18"})
    assert r.status_code == 200
    result = r.json()["result"]
    assert result["protocolVersion"] == "2025-06-18"
    assert result["serverInfo"]["name"] == "ai-collaboration-hub-mcp"
    r = _rpc(mcp_client, "tools/list")
    names = [t["name"] for t in r.json()["result"]["tools"]]
    assert names == ["list_tasks", "get_task", "get_task_files", "post_message",
                     "submit_gpt_result", "request_muse_execution", "get_task_status"]


def test_mcp_unknown_method(mcp_client):
    r = _rpc(mcp_client, "resources/list")
    assert r.json()["error"]["code"] == -32601


def test_mcp_full_gpt_flow(mcp_client, backend_client, auth):
    t = make_task(backend_client, auth, title="MCP 流程任务", assigned_to="gpt")
    tid = t["task_id"]
    # list_tasks finds it
    r = _rpc(mcp_client, "tools/call",
             {"name": "list_tasks", "arguments": {"assigned_to": "gpt"}})
    tasks = json.loads(r.json()["result"]["content"][0]["text"])["tasks"]
    assert any(x["task_id"] == tid for x in tasks)
    # get_task returns full context
    r = _rpc(mcp_client, "tools/call",
             {"name": "get_task", "arguments": {"task_id": tid}})
    task = json.loads(r.json()["result"]["content"][0]["text"])
    assert task["title"] == "MCP 流程任务"
    # post_message from GPT
    r = _rpc(mcp_client, "tools/call",
             {"name": "post_message",
              "arguments": {"task_id": tid, "body": "GPT 分析：建议分三段拍。"}})
    assert json.loads(r.json()["result"]["content"][0]["text"])["posted"] is True
    # submit result -> task goes to review
    r = _rpc(mcp_client, "tools/call",
             {"name": "submit_gpt_result",
              "arguments": {"task_id": tid, "filename": "gpt-result.md",
                            "content": "# 脚本\n第一段…"}})
    out = json.loads(r.json()["result"]["content"][0]["text"])
    assert out["submitted"] is True and out["task_status"] == "review"
    # get_task_files sees the result file (text inline)
    r = _rpc(mcp_client, "tools/call",
             {"name": "get_task_files", "arguments": {"task_id": tid}})
    files = json.loads(r.json()["result"]["content"][0]["text"])["files"]
    assert files[0]["filename"] == "gpt-result.md"
    assert "第一段" in files[0].get("content", "")
    # hand back to Muse
    r = _rpc(mcp_client, "tools/call",
             {"name": "request_muse_execution",
              "arguments": {"task_id": tid, "note": "按脚本生成视频"}})
    out = json.loads(r.json()["result"]["content"][0]["text"])
    assert out["handed_off_to"] == "muse"
    # status query
    r = _rpc(mcp_client, "tools/call",
             {"name": "get_task_status", "arguments": {"task_id": tid}})
    st = json.loads(r.json()["result"]["content"][0]["text"])
    assert st["status"] == "waiting_muse"


def test_mcp_protected_resource_metadata(mcp_client):
    r = mcp_client.get("/.well-known/oauth-protected-resource")
    assert r.status_code == 200
    assert "authorization_servers" in r.json()

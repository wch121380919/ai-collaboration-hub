#!/bin/bash
# Live integration test: backend (8123) + MCP server (8124) + muse-agent.
# Run from the repo root. Exits non-zero on any failure.
set -u
cd "$(dirname "$0")/.."
export DATABASE_URL="sqlite:////tmp/hub-live.db"
export SECRET_KEY="live-test-secret-that-is-long-enough-123456"
export ADMIN_USERNAME=admin ADMIN_PASSWORD=test-pass-123
export AGENT_TOKEN=agent-tok MCP_TOKEN=mcp-tok BACKUP_TOKEN=backup-tok
export BACKEND_PUBLIC_URL=http://localhost:8123 MCP_PUBLIC_URL=http://localhost:8124
export BACKEND_URL=http://localhost:8123
rm -f /tmp/hub-live.db
rm -rf /tmp/agent-work && mkdir -p /tmp/agent-work

fail() { echo "FAIL: $1"; kill $BACK_PID $MCP_PID 2>/dev/null; exit 1; }

.venv/bin/uvicorn app.main:app --app-dir backend --port 8123 --log-level warning &
BACK_PID=$!
.venv/bin/uvicorn server:app --app-dir mcp-server --port 8124 --log-level warning &
MCP_PID=$!
trap 'kill $BACK_PID $MCP_PID 2>/dev/null' EXIT
for i in $(seq 1 20); do curl -fs http://localhost:8123/healthz >/dev/null 2>&1 && break; sleep 0.5; done
curl -fs http://localhost:8124/healthz >/dev/null || fail "mcp healthz"

TOKEN=$(curl -fs -X POST http://localhost:8123/api/auth/login -H 'Content-Type: application/json' \
  -d '{"username":"admin","password":"test-pass-123"}' | python3 -c "import sys,json;print(json.load(sys.stdin)['access_token'])")
[ -n "$TOKEN" ] || fail "login"
echo "ok: login"

TID=$(curl -fs -X POST http://localhost:8123/api/tasks -H "Authorization: Bearer $TOKEN" \
  -H 'Content-Type: application/json' \
  -d '{"title":"联调任务","description":"给小七写脚本","assigned_to":"muse"}' | python3 -c "import sys,json;print(json.load(sys.stdin)['task_id'])")
echo "ok: task $TID"

# --- MCP with service token (test path) ---
R=$(curl -fs -X POST http://localhost:8124/mcp -H "Authorization: Bearer mcp-tok" \
  -H 'Content-Type: application/json' \
  -d '{"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"name":"list_tasks","arguments":{}}}')
echo "$R" | grep -q "联调任务" || fail "mcp list_tasks"
echo "ok: mcp list_tasks"

# --- Full OAuth flow (the path ChatGPT will use) ---
CID=$(curl -fs -X POST http://localhost:8123/oauth/register -H 'Content-Type: application/json' \
  -d '{"redirect_uris":["https://chatgpt.com/connector/oauth/cb"]}' | python3 -c "import sys,json;print(json.load(sys.stdin)['client_id'])")
VERIFIER="verifier-$(python3 -c "print('x'*40)")"
CHALLENGE=$(python3 -c "import base64,hashlib,sys;print(base64.urlsafe_b64encode(hashlib.sha256(sys.argv[1].encode()).digest()).decode().rstrip('='))" "$VERIFIER")
CODE=$(curl -fs -o /dev/null -w "%{redirect_url}" -X POST http://localhost:8123/oauth/authorize \
  --data-urlencode "client_id=$CID" \
  --data-urlencode "redirect_uri=https://chatgpt.com/connector/oauth/cb" \
  --data-urlencode "code_challenge=$CHALLENGE" --data-urlencode "state=s1" \
  --data-urlencode "username=admin" --data-urlencode "password=test-pass-123" \
  --data-urlencode "action=approve" | sed 's/.*code=\([^&]*\).*/\1/')
[ -n "$CODE" ] || fail "oauth authorize"
ATOKEN=$(curl -fs -X POST http://localhost:8123/oauth/token \
  --data-urlencode "grant_type=authorization_code" --data-urlencode "code=$CODE" \
  --data-urlencode "redirect_uri=https://chatgpt.com/connector/oauth/cb" \
  --data-urlencode "code_verifier=$VERIFIER" --data-urlencode "client_id=$CID" \
  | python3 -c "import sys,json;print(json.load(sys.stdin)['access_token'])")
[ -n "$ATOKEN" ] || fail "oauth token"
echo "ok: oauth code+token"
R=$(curl -fs -X POST http://localhost:8124/mcp -H "Authorization: Bearer $ATOKEN" \
  -H 'Content-Type: application/json' \
  -d '{"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"name":"get_task_status","arguments":{"task_id":"'$TID'"}}}')
echo "$R" | grep -q "pending" || fail "mcp call with oauth token"
echo "ok: mcp with OAuth token"

# --- Muse Agent: pickup -> TASK.md -> RESULT.md -> review ---
export AGENT_CONFIG=/tmp/agent-work/config.json
cat > "$AGENT_CONFIG" <<EOF
{"hub_url": "http://localhost:8123", "agent_token": "agent-tok", "backup_token": "backup-tok",
 "agent_id": "muse-agent-test", "poll_interval": 3, "work_dir": "/tmp/agent-work",
 "backup_enabled": false}
EOF
timeout 15 .venv/bin/python muse-agent/agent.py > /tmp/agent-run1.log 2>&1 || true
grep -q "claimed task $TID" /tmp/agent-run1.log || fail "agent pickup (see /tmp/agent-run1.log)"
[ -f "/tmp/agent-work/inbox/$TID/TASK.md" ] || fail "TASK.md not written"
grep -q "联调任务" "/tmp/agent-work/inbox/$TID/TASK.md" || fail "TASK.md content"
echo "ok: agent pickup + TASK.md"
echo "成果说明：已完成" > "/tmp/agent-work/inbox/$TID/RESULT.md"
echo "result content" > "/tmp/agent-work/inbox/$TID/results/out.md"
timeout 15 .venv/bin/python muse-agent/agent.py > /tmp/agent-run2.log 2>&1 || true
grep -q "finished" /tmp/agent-run2.log || fail "agent upload (see /tmp/agent-run2.log)"
ST=$(curl -fs http://localhost:8123/api/tasks/$TID -H "Authorization: Bearer $TOKEN" | python3 -c "import sys,json;print(json.load(sys.stdin)['status'])")
[ "$ST" = "review" ] || fail "task status after agent upload: $ST"
echo "ok: agent upload -> review"

# --- backup via agent token ---
curl -fs -X POST http://localhost:8123/api/admin/backup -H "X-Backup-Token: backup-tok" -o /tmp/backup-live.bin
[ -s /tmp/backup-live.bin ] || fail "backup empty"
echo "ok: backup download ($(wc -c < /tmp/backup-live.bin) bytes)"

echo "ALL LIVE CHECKS PASSED"

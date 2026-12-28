# 部署说明

## 一、Render 部署（推荐，免费）

### 前置条件（已满足）

- 用户已有 Render 免费 Hobby 账号（邮箱 `wch121380919@163.com`，已验证，无卡，0 费用）。**不需要新注册、不需要绑卡。**
- 代码在 `~/workspace/ai-collaboration-hub/`（本机）。

### 步骤 1：把代码推到 GitHub

Render Blueprint 需要从 Git 仓库读取 `render.yaml`。GitHub 免费账号即可：

```bash
cd ~/workspace/ai-collaboration-hub
git init
git add .
git commit -m "AI Collaboration Hub V1.0"
# 在 github.com 新建一个空仓库（Private 即可），然后：
git remote add origin https://github.com/<你的用户名>/ai-collaboration-hub.git
git push -u origin main
```

注意：`.env` 已在 `.gitignore` 里，永远不会被推上去；`hub.db`、`.venv/`、`node_modules/`、`frontend/dist/` 也不会。

### 步骤 2：Blueprint 一键部署

1. 打开 [dashboard.render.com](https://dashboard.render.com)，用已有账号登录；
2. New → **Blueprint** → 选择刚才的 GitHub 仓库；
3. Render 读取根目录的 `render.yaml`，会创建 3 个资源：
   - `hub-backend`（Web 服务，免费）
   - `hub-mcp`（Web 服务，免费）
   - `hub-db`（PostgreSQL，免费）；
4. 点 **Apply**，等构建完成（首次约 3–5 分钟）。

### 步骤 3：同步 MCP_TOKEN（必须做，否则 MCP 连不上后端）

Render 不能在服务之间复制自动生成的密钥，所以：

1. 打开 `hub-backend` → Environment，复制 `MCP_TOKEN` 的值；
2. 打开 `hub-mcp` → Environment → Add Environment Variable，`MCP_TOKEN` = 刚才复制的值，保存；
3. `hub-mcp` 会自动重新部署。

同时记下两个地址（Services 列表里能看到）：

- 后端：`https://hub-backend-xxxx.onrender.com`
- MCP：`https://hub-mcp-xxxx.onrender.com`

### 步骤 4：设置管理员密码

`render.yaml` 里 `ADMIN_PASSWORD` 是自动生成的随机值。打开 `hub-backend` → Environment 查看并记下来，用它登录网页；登录后如果想改密码，改这个环境变量并重新部署（V1.0 没有网页改密码功能）。

### 步骤 5：装 Muse Agent（用户电脑）

按 [docs/MUSE_AGENT.md](MUSE_AGENT.md) 操作。装好后 Agent 每天凌晨 3 点自动备份数据库到用户电脑。

### 步骤 6：验证（四件事分别验收）

| 检查项 | 怎么验 |
|---|---|
| 部署成功 | 两个 Web 服务状态都是 Live，`https://hub-backend-xxxx.onrender.com/healthz` 返回 `{"ok":true}` |
| 网页能打开 | 打开后端地址登录，5 个页面都能进；手机浏览器打开也能用 |
| Muse 已接入 | 首页显示 Muse Agent 在线；新建一个分给小七的任务，Agent 自动领取，`inbox/` 里出现 TASK.md |
| GPT 已接入 | 见 [docs/GPT_MCP.md](GPT_MCP.md)，需用户在 ChatGPT 里操作验证 |

---

## 二、本地 Docker 开发

```bash
cp .env.example .env   # 填 SECRET_KEY（开发用任意长字符串即可）
docker compose -f deploy/docker-compose.yml up -d --build
cd frontend && npm install && npm run dev   # http://localhost:5173
```

- 后端：http://localhost:8000（`/healthz`、`/api/*`）
- MCP：http://localhost:8001（`/mcp`、`/healthz`）
- 数据库：PostgreSQL，`localhost:5432`，账号 `hub` / `hub-dev-only`
- Caddy：http://localhost（反代 API；前端需先 `npm run build` 生成 `frontend/dist`）

停止：`docker compose -f deploy/docker-compose.yml down`（加 `-v` 会删掉本地数据库卷）。

---

## 三、每日备份（强制）

免费 PostgreSQL **创建后 30 天过期**，过期数据就没了。备份是强制要求：

- **自动**：Muse Agent 每天凌晨 3 点调用 `/api/admin/backup`，备份文件存在用户电脑 `agent-work/backups/`，保留最近 14 份。
- **手动**：网页 → 系统设置 → 立即下载备份；或命令行：
  ```bash
  HUB_URL=https://hub-backend-xxxx.onrender.com BACKUP_TOKEN=... \
    ./deploy/backup/backup.sh
  ```
- **恢复测试**（每月做一次）：
  ```bash
  # PostgreSQL：
  DATABASE_URL=postgres://hub:xxx@host:5432/hub \
    ./deploy/backup/restore.sh deploy/backup/hub-backup-YYYYMMDD-HHMMSS.sql
  # 恢复前先停掉后端；恢复会覆盖目标数据库。
  ```

---

## 四、常见问题

**网页打开很慢 / 第一次访问要等一分钟**
免费 Web 服务 15 分钟无流量就休眠，首次访问唤醒约 1 分钟。这是免费套餐的正常现象，不是故障。保持 Agent 每 30 秒心跳并不能唤醒 Render（心跳走 API 本身就会唤醒它——实际上 Agent 的轮询会让后端保持唤醒，但 MCP 服务没有常驻调用者，仍会休眠，首次调用需等待唤醒）。

**数据库 30 天到期怎么办**
到期前 Render 会提醒。在新数据库建好后，用最近的备份文件恢复（上面第三节），再把新数据库的连接字符串换到 `hub-backend` 的 `DATABASE_URL` 环境变量。备份文件在用户电脑上，不在 Render 上，所以不会跟着过期。

**MCP 服务报 401 / 连不上后端**
先检查 `hub-mcp` 的 `MCP_TOKEN` 是否和 `hub-backend` 的完全一致（步骤 3）。

**上传文件失败**
单文件 ≤ 10 MB，单任务文件总和 ≤ 50 MB；类型白名单见 `backend/app/config.py` 的 `ALLOWED_EXTENSIONS`。超了会返回 413 / 400。

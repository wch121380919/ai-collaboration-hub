# 安全说明（交接包第八节逐项对照）

| 要求 | 实现位置 | 说明 |
|---|---|---|
| 全站 HTTPS | Render 自带 TLS；Caddy 自动证书（自托管） | 本地开发用 http，仅限本机 |
| 强密码哈希 | `backend/app/security.py` | PBKDF2-HMAC-SHA256，60 万次迭代，16 字节随机盐；密码原文不存、不记日志 |
| 安全 Session | `backend/app/security.py` | JWT（HS256），12 小时过期，密钥来自 `SECRET_KEY` 环境变量 |
| 不开放公开注册 | `backend/app/main.py` 启动种子 | 只有启动时创建的管理员账号；没有任何注册接口 |
| 数据库不暴露公网 | `render.yaml` / `deploy/docker-compose.yml` | Render 的数据库只接受内部连接；Docker 版只在需要时映射 5432 到本机 |
| MCP 接口使用独立认证 | `backend/app/routers/oauth.py`、`mcp-server/server.py` | ChatGPT 用 OAuth 2.1 access token；MCP 服务用独立的 `MCP_TOKEN` 调后端；两者不混用 |
| Agent 使用独立身份凭证 | `backend/app/deps.py` | `X-Agent-Token: AGENT_TOKEN`，与用户 JWT、MCP 令牌完全分开 |
| 上传文件限制大小和类型 | `backend/app/routers/tasks.py`、`backend/app/config.py` | 单文件 ≤ 10 MB、单任务 ≤ 50 MB；扩展名白名单，可执行文件直接拒绝 |
| 防止路径穿越和任意文件读取 | `backend/app/routers/tasks.py`、`backend/app/models.py` | 文件名经过滤（只留字母数字和 `-_. `），文件按 id 存数据库，不经过文件系统路径寻址 |
| 防止未经授权的跨用户访问 | `backend/app/deps.py` | 全部业务接口都要 JWT / Agent / MCP 凭证；单用户系统，无跨用户数据 |
| 接口限流 | `backend/app/rate_limit.py` | 登录/令牌接口 10 次/分钟/IP，其余 API 120 次/分钟/IP，超了返回 429 |
| 日志禁止记录密码、令牌和敏感信息 | 全项目 | 日志只记事件和 id；密码、JWT、token、验证码从不写日志；备份文件不含密钥（密钥在环境变量里） |
| 每日自动备份及恢复测试 | `muse-agent/agent.py`、`deploy/backup/` | Agent 每天 3 点备份到用户电脑，保留 14 份；`restore.sh` + 部署文档写明恢复步骤 |
| 仅允许必要的公网端口 | `render.yaml` / `deploy/Caddyfile` | Render 只暴露两个 Web 服务的 443；Docker 版只开 80/443（Caddy）和开发用的 8000/8001/5432（本机） |

## 密钥清单（全部来自环境变量，代码里没有任何真密钥）

| 密钥 | 用途 | 谁持有 |
|---|---|---|
| `SECRET_KEY` | JWT 签名 | 仅后端 |
| `ADMIN_PASSWORD` | 管理员登录 | 用户（Render 仪表盘里查看） |
| `AGENT_TOKEN` | Muse Agent 身份 | 后端 + 用户电脑的 Agent |
| `MCP_TOKEN` | MCP 服务间调用 | 后端 + MCP 服务（两边必须一致） |
| `BACKUP_TOKEN` | 触发备份下载 | 后端 + 用户电脑的 Agent |

轮换方法：改 Render 环境变量并重新部署（后端 + MCP 两边一起改 `MCP_TOKEN`）。

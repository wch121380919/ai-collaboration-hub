# API 参考

基准地址：`https://<backend-host>`。除 `/healthz` 和 OAuth 发现文档外，全部接口都需要认证。

## 认证方式

| 调用方 | 方式 |
|---|---|
| 网页用户 | `Authorization: Bearer <JWT>`（`POST /api/auth/login` 获取，12 小时有效） |
| Muse Agent | `X-Agent-Token: <AGENT_TOKEN>` |
| MCP 服务器 | `Authorization: Bearer <MCP_TOKEN>`（服务间调用；同时也被接受为 GPT 身份） |
| 备份服务 | `X-Backup-Token: <BACKUP_TOKEN>`（仅 `/api/admin/backup`） |

## 认证

| 接口 | 功能 |
|---|---|
| `POST /api/auth/login` | 用户名+密码登录，返回 JWT |
| `GET /api/auth/me` | 当前登录用户 |

## 任务

| 接口 | 功能 |
|---|---|
| `POST /api/tasks` | 创建任务 |
| `GET /api/tasks?status=&assigned_to=&q=&limit=&offset=` | 任务列表（过滤+搜索+分页） |
| `GET /api/tasks/{id}` | 任务详情（含 reference_files / result_files / conversation_history） |
| `PATCH /api/tasks/{id}` | 更新标题、说明、优先级、分配、状态（状态流转受 `VALID_TRANSITIONS` 校验） |
| `POST /api/tasks/{id}/claim` | 领取任务（`{claimed_by: muse\|gpt\|user}`，仅 pending 可领，暂停中不可领） |
| `POST /api/tasks/{id}/pause` | 暂停 |
| `POST /api/tasks/{id}/resume` | 继续 |
| `POST /api/tasks/{id}/cancel` | 取消（状态改为 failed） |
| `POST /api/tasks/{id}/retry` | 重试（failed → pending） |
| `POST /api/tasks/{id}/messages` | 发消息（`{author, body, kind}`） |
| `GET /api/tasks/{id}/messages` | 消息列表 |
| `POST /api/tasks/{id}/artifacts` | 上传文件（multipart，`kind=reference\|result`） |
| `GET /api/tasks/{id}/artifacts` | 文件列表（元数据，不含内容） |
| `GET /api/tasks/{id}/artifacts/{aid}/download` | 下载文件（带 `X-SHA256` 校验头） |
| `POST /api/tasks/{id}/handoff` | 交接（`{to: gpt\|muse, note}`，状态改为 waiting_gpt / waiting_muse） |

任务状态：`pending → claimed → working → waiting_gpt / waiting_muse → review → completed`，任意一步可进 `failed`；`failed` 可重试回 `pending`。

## Agent

| 接口 | 功能 |
|---|---|
| `POST /api/agent/heartbeat` | 心跳（`{agent_id, status, current_task_id, meta}`） |
| `GET /api/agent/next-task` | 取最旧的 pending、未暂停、分给 Muse 的任务（不自动领取，需再调 claim） |

## 管理

| 接口 | 功能 |
|---|---|
| `GET /api/admin/status` | 系统状态（任务统计、在线 Agent、数据库大小、运行时间） |
| `GET /api/admin/audit?limit=` | 操作审计日志 |
| `POST /api/admin/backup` | 下载全库备份（管理员 JWT 或备份令牌） |

## OAuth（供 ChatGPT MCP 插件）

| 接口 | 功能 |
|---|---|
| `GET /.well-known/oauth-authorization-server` | 授权服务器发现文档（PKCE 只支持 S256） |
| `POST /oauth/register` | 动态客户端注册（RFC 7591） |
| `GET /oauth/authorize` | 授权页（管理员登录 + 确认） |
| `POST /oauth/authorize` | 提交授权/拒绝 |
| `POST /oauth/token` | 换 token（authorization_code / refresh_token） |
| `POST /api/oauth/introspect` | 令牌校验（RFC 7662，仅 MCP 服务凭证） |

## 实时通知

`GET /ws/notifications?token=<JWT>`（WebSocket）。任务创建、更新、领取、消息、文件、交接、暂停、取消、重试时推送 `{"event", "task_id", "data"}`。客户端每 30 秒发一次 ping 保活。

## MCP（`https://<mcp-host>/mcp`，Streamable HTTP）

JSON-RPC 2.0，`initialize` / `tools/list` / `tools/call` / `ping`。工具：`list_tasks`、`get_task`、`get_task_files`、`post_message`、`submit_gpt_result`、`request_muse_execution`、`get_task_status`。认证：OAuth access token（经后端 introspection 校验）或 MCP 服务令牌（仅本地测试用）。

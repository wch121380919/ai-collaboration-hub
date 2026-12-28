# 测试报告 — 双 AI 协作中枢 V1.0

测试日期：2026-12-29。测试环境：本机（Python 3.12.3、Node 24、SQLite 临时库 + 真实 HTTP 联调）。

## 一、自动化测试

| 套件 | 结果 |
|---|---|
| `pytest tests/`（API、OAuth、MCP，共 20 个用例） | **20/20 通过** |
| `tests/live_test.sh`（后端 + MCP 真跑起来，OAuth 全流程 + Agent 闭环 + 备份） | **全部通过** |
| 前端构建（`vue-tsc` 类型检查 + `vite build` + PWA 生成） | **通过**，`dist/` 152 KB |
| `render.yaml` / `docker-compose.yml` YAML 解析 | **通过** |

运行方法：

```bash
python -m pytest tests/ -q          # 单元 + API + MCP 测试
bash tests/live_test.sh              # 真实联调（起两个服务跑全流程）
cd frontend && npm run build         # 前端构建
```

## 二、验收标准逐项对照（交接包第十一节）

| # | 验收项 | 结果 | 证据 |
|---|---|---|---|
| 1 | 用户能通过一个网页登录 | ✅ 通过（本地） | `test_api.py::test_login_ok_and_me`；前端 LoginView + 路由守卫；Render 部署后需用户再验一次 |
| 2 | 手机和电脑使用同一账户及任务数据 | ✅ 通过（本地） | 同一套 API + JWT；PWA manifest 已生成，`dist/manifest.webmanifest`；真机验证待用户部署后做 |
| 3 | 用户提交任务后 Muse 能自动领取 | ✅ 通过 | 联调 `agent pickup + TASK.md`；`test_api.py::test_agent_next_task_and_heartbeat` |
| 4 | Muse 能上传文件和执行结果 | ✅ 通过 | 联调 `agent upload -> review`；`test_api.py::test_artifacts_upload_download_and_type_block` |
| 5 | GPT 能通过已验证的连接读取任务 | ⏳ **待用户验证** | MCP 服务器已实现并通过本地测试（`test_mcp.py` 全流程 + 联调 OAuth token 调用），但 ChatGPT 一端需用户在自己的账号里操作；且按 OpenAI 帮助中心，自定义 MCP 只对 Business/Enterprise/Edu 工作区开放 |
| 6 | GPT 能提交分析和提示词 | ⏳ **待用户验证** | 同上。本地已验证 `submit_gpt_result`（提交 → 待审核）和 `post_message` |
| 7 | Muse 能读取 GPT 的结果继续执行 | ✅ 通过（本地） | Agent 领取 `waiting_muse` 任务的闭环已验证；GPT 结果以成果文件形式存在任务里，Agent 下载后交给本地 Muse 会话 |
| 8 | 双方消息能在任务中完整保存 | ✅ 通过 | 消息表 + `conversation_history` 镜像；`test_handoff_and_messages` 断言两者一致 |
| 9 | 断线后能恢复任务状态 | ✅ 通过（本地） | Agent 断线重连 + 状态轮询已实现并联调；任务状态存在数据库里，服务重启不丢。Render 休眠唤醒约 1 分钟是免费套餐固有限制 |
| 10 | 不会重复执行同一任务 | ✅ 通过 | `claim` 只允许 pending 任务领取一次（重复领返回 409）；Agent 本地 `state.json` 二次去重 |
| 11 | 用户可以随时暂停和取消任务 | ✅ 通过 | `test_claim_pause_resume_cancel_retry`：暂停/继续/取消/重试全流程；暂停中的任务 Agent 会跳过 |
| 12 | 文件权限隔离正常 | ✅ 通过 | 全部文件接口都要认证；文件名过滤防路径穿越；可执行类型直接拒绝；数据库不暴露公网 |
| 13 | 数据备份和恢复成功 | ✅ 通过（本地） | 备份接口返回完整 SQLite 副本（联调 114,688 字节）；`restore.sh` 已写；PostgreSQL 的 `pg_dump` 路径因本机无 Postgres 未实测，属待部署后验证项 |

## 三、测试中发现并修复的 3 个真 bug

1. **MCP 服务调后端报 `Invalid port: ':1]'`**：本机代理环境变量的 `no_proxy` 里有 `[::1]` 这种带方括号的 IPv6 写法，httpx 默认读环境变量时解析失败。修复：MCP 服务器和 Agent 的 httpx 客户端全部加 `trust_env=False`（服务器之间直连，不走代理）。
2. **上传成果后任务的 `result_files` 变成 `[null]`**：`upload_artifact` 在 `db.flush()` 之前就取了 `art.id`（此时还是 None）。修复：先 `flush()` 再写文件列表；创建任务的审计日志同理。
3. **Agent 启动崩溃 `IsADirectoryError: '.'`**：`Path("")` 是 `Path(".")` 且恒为真，`Path(env) or default` 写法失效。修复：先判空字符串再构造 Path；联调脚本里 `AGENT_CONFIG` 改为 export。

## 四、未验证项（诚实清单）

- **Render 实际部署**：没有 Render 账号操作权限，也不创建账号。`render.yaml` 已写好且 YAML 校验通过，需用户在已有免费账号里点 Blueprint 部署，部署后按 README 的四项分别验收。
- **ChatGPT 接入 MCP**：见验收第 5、6 项。需用户在 ChatGPT 网页端操作；个人账号可能因计划限制无法添加（见 docs/GPT_MCP.md）。
- **PostgreSQL 真实环境**：本地测试用 SQLite；Postgres 的 `pg_dump` 备份路径、`timestamptz` 行为需部署后验证（代码里时间比较已按 naive UTC 处理，避免 SQLite/Postgres 差异）。
- **Docker Compose 全栈启动**：本机没有 Docker，只校验了 YAML 和两个 Dockerfile 的内容；首次 `docker compose up` 需用户或有 Docker 的环境跑一次。
- **真机 PWA**：构建产物已生成，手机「添加到主屏幕」需部署后在真机上验证。

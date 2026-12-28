# 双 AI 协作中枢 V1.0

一个入口，两个 AI，一个协作系统。

用户只负责下达任务和确认成果；GPT 负责思考与编写；小七（Muse）负责执行与交付；协作中枢负责传递、保存和协调。

## 这是什么

云端协作服务器：GPT 和 Muse 共享任务、消息、文件和执行结果，用户通过一个网页（电脑和手机都能用）下达任务、查看进度、确认成果，不用在软件之间来回切换。

- **执行负责人**：小七（Muse）
- **技术设计与方案审核**：GPT
- **最终使用者**：用户

## 架构

```
用户（网页 / 手机 PWA）
        │ HTTPS
        ▼
┌────────────────────────────── Render 免费套餐 ──────────────────────────────┐
│  hub-backend (FastAPI + PostgreSQL)   hub-mcp (MCP Streamable HTTP)        │
│  任务 / 消息 / 文件 / 备份 / OAuth 2.1   7 个 MCP 工具（供 ChatGPT 调用）     │
└──────────────────────────────────────────────────────────────────────────────┘
        ▲ 出站轮询 / 心跳（只出站，绝不开放入站端口）
        │
  muse-agent（用户电脑上的桥接器）
        │ 写 TASK.md / 读 RESULT.md
        ▼
  本地 Muse 会话（执行者）
```

## 技术栈

| 部分 | 技术 |
|---|---|
| 前端 | Vue 3 + TypeScript + Vite + PWA |
| 后端 | Python FastAPI + SQLAlchemy |
| 数据库 | PostgreSQL（Render）/ SQLite（本地开发） |
| 实时消息 | WebSocket |
| 文件存储 | 数据库内（免费套餐没有持久磁盘） |
| HTTPS | Caddy 自动证书（自托管）；Render 自带 TLS |
| 容器 | Docker Compose（本地开发） |
| GPT 接入 | MCP Streamable HTTP + OAuth 2.1（PKCE S256） |

首版不引入 Kubernetes、Redis。

## 快速开始

### 本地开发

```bash
cp .env.example .env        # 填好 SECRET_KEY 和三个 token
docker compose -f deploy/docker-compose.yml up -d --build   # 数据库 + 后端 + MCP + Caddy
cd frontend && npm install && npm run dev                    # 前端 http://localhost:5173
```

默认管理员账号：`admin` / `change-me-now`（首次启动时创建，立即改掉）。

### 部署到 Render（免费，不用信用卡）

用户已有 Render 免费 Hobby 账号（已验证，无卡，0 费用）。完整步骤见 [docs/DEPLOY.md](docs/DEPLOY.md)，要点：

1. 把代码推到 GitHub；
2. Render 控制台 → New → Blueprint → 选仓库，`render.yaml` 一键部署（后端 + MCP + PostgreSQL）；
3. 把 `hub-backend` 的 `MCP_TOKEN` 复制到 `hub-mcp` 的环境变量里；
4. 在用户电脑上装好 Muse Agent（见 [docs/MUSE_AGENT.md](docs/MUSE_AGENT.md)），它每天凌晨 3 点自动备份数据库到用户电脑。

## 目录结构

```
ai-collaboration-hub/
├── frontend/          # Vue 3 + TS + PWA（5 个页面）
├── backend/           # FastAPI：任务、消息、文件、Agent、备份、OAuth
├── mcp-server/        # MCP Streamable HTTP：7 个工具
├── muse-agent/        # 用户电脑上的桥接器（只出站轮询）
├── deploy/            # docker-compose.yml、Caddyfile、备份脚本
├── docs/              # 部署 / GPT 接入 / Agent 安装 / API / 限制 / 安全
├── tests/             # pytest + 真实联调脚本
├── render.yaml        # Render Blueprint 一键部署
├── .env.example
└── TEST_REPORT.md     # 按交接包第十一节验收标准逐项自测的结果
```

## 验收状态（诚实版）

已验证（本地实测，见 [TEST_REPORT.md](TEST_REPORT.md)）：

- ✅ 后端全部 API、任务 8 种状态、暂停/继续/取消/重试
- ✅ MCP 7 个工具、OAuth 2.1 全流程（PKCE S256）、Token 校验
- ✅ Muse Agent 领取 → TASK.md → 上传成果 → 待审核闭环
- ✅ 每日备份接口与下载、前端构建通过

待用户验证（我验证不了，如实写明，不伪造）：

- ⏳ **Render 实际部署**：代码和 `render.yaml` 已就绪，需用户在已有账号里点 Blueprint 部署。
- ⏳ **ChatGPT 接入 MCP**：MCP 服务器已按 ChatGPT 2026 年 12 月实际支持的方式实现（Plugins → Add custom MCP server，Streamable HTTP + OAuth），但需用户在自己的 ChatGPT 账号里操作；且按 OpenAI 帮助中心，自定义 MCP 服务器只对 **Business / Enterprise / Edu 工作区**开放，个人账号可能无法添加。详见 [docs/GPT_MCP.md](docs/GPT_MCP.md)。

部署成功、网页能打开、Muse 已接入、GPT 已接入是四件不同的事，必须分别验收，不要混为一谈。

## 免费套餐的限制（已消化进设计，详见 docs/LIMITATIONS.md）

- Web 服务 512 MB 内存 / 0.1 CPU，15 分钟无流量休眠、唤醒约 1 分钟。
- 免费 PostgreSQL 只有 1 GB，**创建后 30 天过期**——每日自动备份是强制要求，不是可选项。
- 没有持久磁盘：文件存在数据库里（单文件 ≤ 10 MB，单任务 ≤ 50 MB）。
- 带宽 5 GB/月。

## 安全

见 [docs/SECURITY.md](docs/SECURITY.md)：HTTPS、强密码哈希（PBKDF2）、Session JWT、独立 Agent/MCP/备份凭证、不开放公开注册、数据库不暴露公网、上传类型与大小限制、防路径穿越、接口限流、日志不记密码令牌、每日备份。

## 红线（交接包原话）

- 不得擅自购买云服务器、域名或任何付费服务；不创建云账号、不产生费用。
- 禁止购买付费 AI API Key；禁止用账号 Cookie 冒充登录；禁止索取或使用用户账号密码。
- 不得破坏 Muse 现有工作环境和功能。
- GPT 接入必须用 ChatGPT 当前实际支持的 MCP 自定义 App 接入方式；不许把 OpenAI API Key、浏览器 Cookie 或模拟登录当替代方案；账户无法连接时先完成其余功能并明确报告限制，绝不伪造 GPT 已接通。

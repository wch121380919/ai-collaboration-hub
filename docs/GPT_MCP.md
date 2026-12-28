# GPT（ChatGPT）MCP 接入说明

> **当前状态：待用户验证。** MCP 服务器已按 ChatGPT 当前实际支持的方式实现并通过本地联调测试，但我无法登录用户的 ChatGPT 账号验证连接，**绝不声称 GPT 已接通**。请用户按下面步骤操作，成功后在对话里用 `@协作中枢` 调用一次 `list_tasks`，看到任务列表才算接通。

## 一、ChatGPT 现在支持什么（2026 年 12 月核实）

- 入口：ChatGPT **网页端** → **Plugins**（`chatgpt.com/plugins`）→ `+` → **Add custom MCP server**。手机 App 里不能添加。
- 传输：远程服务器，**SSE 或 Streamable HTTP**；本项目用 Streamable HTTP，端点是 `https://<mcp-host>/mcp`。
- 认证三选一：**OAuth** / **No authentication** / **OAuth or no authentication**。ChatGPT **不能发送 API Key**，也不能用 client credentials；私有服务器必须用 OAuth。本项目实现了完整的 OAuth 2.1 授权服务器（见第四节）。
- **计划限制（重要）**：按 OpenAI 帮助中心 2026 年 12 月的说明，自定义 MCP 服务器只对 **Business / Enterprise / Edu 工作区**开放，由管理员或所有者创建和发布。如果用户的 ChatGPT 是个人免费版或 Plus，Plugins 页面里可能根本没有 "Add custom MCP server" 入口——那就是账号权限不够，不是服务器的问题。遇到这种情况请先看第六节的替代方案。

## 二、接入步骤

1. 确认 `hub-mcp` 已部署并能访问：打开 `https://<mcp-host>/healthz`，应返回 `{"ok": true}`。
2. 在 ChatGPT 网页端打开 `chatgpt.com/plugins`，点 `+` → **Add custom MCP server**。
3. 名称填 `AI 协作中枢`（或任意），Connection 填 MCP 地址：
   ```
   https://hub-mcp-xxxx.onrender.com/mcp
   ```
4. Authentication 选 **OAuth**。
5. 读风险提示，勾选 **I understand and want to continue**，点 **Create as a plugin**。
6. ChatGPT 会跳转到中枢的授权页（`https://<backend-host>/oauth/authorize`）：用中枢管理员账号登录，点「登录并授权」。
7. 回到 ChatGPT，查看发现的工具，应为 7 个：`list_tasks`、`get_task`、`get_task_files`、`post_message`、`submit_gpt_result`、`request_muse_execution`、`get_task_status`。
8. 安装插件，新开一个对话，输入 `@` 选择「AI 协作中枢」，说一句话测试，例如：「列出等待 GPT 的任务」。

## 三、验证方法

- 在 ChatGPT 里让 GPT 调用 `list_tasks`，应返回中枢里真实的任务列表；
- 再让 GPT 调用 `get_task_status` 查一个任务，应返回真实状态；
- 最后让 GPT 对一个测试任务调用 `post_message`，然后打开中枢网页 → 任务中心 → 该任务，应能看到 GPT 发来的消息。

三项都通过才算 GPT 已接入。任何一项失败，先看第五节排查，不要声称已接通。

## 四、本项目 OAuth 实现（给技术审核用）

- 发现文档：`https://<backend-host>/.well-known/oauth-authorization-server`
- 动态注册：`POST /oauth/register`（RFC 7591，公开客户端，无密钥）
- 授权：`GET /oauth/authorize`（中枢管理员登录 + 确认页）
- 令牌：`POST /oauth/token`（authorization_code + refresh_token）
- PKCE：**只接受 S256**（ChatGPT 拒绝不支持 S256 的服务器）
- 校验：`POST /api/oauth/introspect`（RFC 7662，仅 MCP 服务凭证可调）
- 令牌有效期：access token 1 小时，refresh token 30 天；授权码一次有效、10 分钟过期。
- MCP 端的受保护资源元数据：`https://<mcp-host>/.well-known/oauth-protected-resource`

本地测试：`tests/test_oauth.py`（注册→授权→换 token→刷新→吊销校验全流程）和 `tests/live_test.sh`（真实 HTTP 下 OAuth + MCP 调用）均通过。

## 五、排查

| 现象 | 可能原因 | 办法 |
|---|---|---|
| Plugins 里没有 "Add custom MCP server" | 账号不是 Business/Enterprise/Edu 工作区 | 见第六节替代方案；或升级工作区（需用户自己决定，不代办） |
| 创建插件时提示无法连接 | MCP 服务休眠（免费套餐 15 分钟无流量休眠） | 先访问一次 `https://<mcp-host>/healthz` 唤醒，约 1 分钟，再重试 |
| 授权页打不开 | 后端地址不对或后端休眠 | 先访问后端 `/healthz` 唤醒；确认授权地址是后端域名，不是 MCP 域名 |
| 工具列表为空 | MCP 服务没拿到后端地址或 MCP_TOKEN 不一致 | 检查 `hub-mcp` 的 `MCP_TOKEN` 是否与 `hub-backend` 一致（部署说明步骤 3） |
| 工具调用报 401 | OAuth 令牌过期 | 在 ChatGPT 里重新授权（refresh token 30 天有效，过期后需重新走授权） |

本地自查工具：MCP Inspector（`npx @modelcontextprotocol/inspector@latest`），连 `https://<mcp-host>/mcp`，先确认服务器本身没问题，再去 ChatGPT 里试。

## 六、如果账号无法连接 MCP（替代方案，不伪造）

如果用户的 ChatGPT 计划不支持自定义 MCP 服务器，第四阶段（GPT 接入）即判定为**受账号限制、未完成**，其余功能不受影响，协作改走手动交接（一直以来的方式）：

1. 用户把任务发给小七；
2. 小七整理成「交接包」（目标、背景、要求、参考文件）发给用户；
3. 用户粘贴发给 GPT；
4. GPT 的产出用户发回给小七；
5. 小七执行并交付。

等账号条件满足（例如换成 Business 工作区）再按第二节重新接入。不要用 OpenAI API Key、浏览器 Cookie 或模拟 ChatGPT 登录作为替代方案——交接包明确禁止。

# Muse Agent 安装说明

## 一、这是什么

Muse Agent 是跑在用户电脑上的**桥接器**，不是另一个 Muse，也不会替换现有 Muse。

它只做四件事：

1. 每 30 秒向云端中枢发心跳、轮询待处理任务（**只出站连接，绝不开放用户电脑的任何入站端口**）；
2. 领取分给小七的任务，下载授权参考文件，写一份 `TASK.md` 放进本地收件箱；
3. 本地 Muse 会话执行完、把成果放进 `results/` 并写好 `RESULT.md` 后，Agent 把成果上传到中枢，任务改为待审核；
4. 每天凌晨 3 点自动备份数据库到用户电脑（免费 PostgreSQL 30 天过期，备份是强制要求）。

执行者始终是本地的 Muse 会话本身；Agent 只是传话和搬运。

## 二、安装

```bash
cd ~/workspace/ai-collaboration-hub/muse-agent
pip install -r requirements.txt        # 只有 httpx 一个依赖
cp config.example.json ~/workspace/ai-collaboration-hub/agent-work/config.json
```

编辑 `agent-work/config.json`，填好：

| 字段 | 说明 |
|---|---|
| `hub_url` | 后端地址，例如 `https://hub-backend-xxxx.onrender.com` |
| `agent_token` | 与 Render 上 `hub-backend` 的 `AGENT_TOKEN` 完全一致 |
| `backup_token` | 与 Render 上 `hub-backend` 的 `BACKUP_TOKEN` 完全一致 |
| `agent_id` | 任意标识，默认 `muse-agent-local` |
| `poll_interval` | 轮询间隔秒数，默认 30 |
| `backup_enabled` | 是否每天自动备份，默认 true |
| `backup_hour` | 备份的本地小时，默认 3（凌晨 3 点） |

三个 token 在 Render 控制台 `hub-backend` → Environment 里查看（部署时自动生成的），复制过来即可，不要重新生成。

## 三、运行

前台测试（先跑一次看日志）：

```bash
python3 ~/workspace/ai-collaboration-hub/muse-agent/agent.py
```

看到 `muse-agent started` 和 `claimed task ...` 即正常。按 Ctrl+C 停止。

常驻运行（systemd 用户服务）：

```bash
mkdir -p ~/.config/systemd/user
cp ~/workspace/ai-collaboration-hub/muse-agent/ai-collaboration-agent.service \
   ~/.config/systemd/user/
systemctl --user daemon-reload
systemctl --user enable --now ai-collaboration-agent.service
systemctl --user status ai-collaboration-agent.service   # 看状态
journalctl --user -u ai-collaboration-agent.service -f  # 看日志
```

## 四、本机目录结构

```
agent-work/
├── config.json            # 配置（token 在这里，不要发给别人）
├── state.json             # 已领取任务、最后备份日期（去重用）
├── agent.log              # 运行日志
├── inbox/<task_id>/
│   ├── TASK.md            # Agent 写的任务交接单（给本地 Muse 会话）
│   ├── refs/...           # 从中枢下载的参考文件
│   └── results/...        # 本地 Muse 会话放成果的地方
│   └── RESULT.md          # 本地 Muse 会话写完成说明
└── backups/
    └── hub-backup-YYYYMMDD-HHMMSS.sql   # 每日数据库备份
```

## 五、本地 Muse 会话怎么配合

1. Agent 领取任务后，`inbox/<task_id>/TASK.md` 里有标题、说明、对话记录和参考文件清单；
2. 本地 Muse 会话按 TASK.md 执行（视频生成、文件操作都和原来一样，不受影响）；
3. 做完后把成果文件放进 `results/`，写一个 `RESULT.md`（做了什么、文件清单、注意点）；
4. Agent 下一次轮询（30 秒内）自动上传成果、发消息、把任务改成待审核。

## 六、行为与限制

- **去重**：已领取的任务记在 `state.json` 里，不会重复领取；中枢端 `claim` 也只允许 pending 状态的任务被领一次。
- **暂停/取消**：用户在网页上暂停或取消任务后，Agent 下一次轮询会看到并停止处理（RESULT.md 已写好但任务被取消时，本次上传会被跳过）。
- **断线重连**：网络中断时 Agent 只记日志、退避重试，不会崩溃；恢复后自动继续。
- **失败**：领取、下载、上传任何一步失败都会记入 `agent.log` 并在中枢任务里留错误消息，不会静默丢任务。
- **最多 3 个并行任务**：超过 3 个已领取任务时不再领新的，等有任务完成再领。
- **备份**：每天凌晨 3 点（本地时间）下载一次全库备份，保留最近 14 份；备份失败会记日志，不影响任务轮询。

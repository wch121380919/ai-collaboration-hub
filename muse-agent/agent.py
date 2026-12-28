"""Muse Agent — bridge between the cloud hub and the local Muse session.

What this is NOT: it does not replace Muse, and it does not execute tasks
by itself. Muse (the local agent) is the executor. This adapter only:

1. Polls the hub (outbound HTTPS only — it never opens any port on the
   user's computer).
2. Sends a heartbeat and picks up the next task assigned to Muse.
3. Claims it, downloads its authorised reference files, and writes a
   TASK.md handoff file into the local inbox for the Muse session to run.
4. Watches the task folder for RESULT.md + result files left by the Muse
   session, uploads them to the hub, and moves the task to review.
5. Respects pause/cancel from the hub, deduplicates claims, logs errors,
   reconnects after outages, and triggers the daily database backup
   (the free Render PostgreSQL expires after 30 days).

Local layout (WORK_DIR, default ~/workspace/ai-collaboration-hub/agent-work):
  inbox/<task_id>/TASK.md        <- written by this agent (what to do)
  inbox/<task_id>/refs/...       <- downloaded reference files
  inbox/<task_id>/RESULT.md      <- written by the Muse session when done
  inbox/<task_id>/results/...    <- result files to upload
  state.json                     <- claimed tasks, last backup date
  agent.log
"""
import json
import os
import sys
import time
import traceback
from datetime import date, datetime
from pathlib import Path

import httpx

DEFAULT_WORK_DIR = Path.home() / "workspace" / "ai-collaboration-hub" / "agent-work"


def _env(name: str, default: str = "") -> str:
    return os.environ.get(name, default)


class Config:
    def __init__(self):
        env_cfg = _env("AGENT_CONFIG", "")
        # NOTE: Path("") is Path(".") and is truthy, so never do
        # `Path(env) or default` — check the string first.
        cfg_path = Path(env_cfg) if env_cfg else (DEFAULT_WORK_DIR / "config.json")
        cfg = {}
        if cfg_path.exists():
            cfg = json.loads(cfg_path.read_text())
        self.hub_url = _env("HUB_URL", cfg.get("hub_url", "http://localhost:8000")).rstrip("/")
        self.agent_token = _env("AGENT_TOKEN", cfg.get("agent_token", ""))
        self.backup_token = _env("BACKUP_TOKEN", cfg.get("backup_token", ""))
        self.agent_id = _env("AGENT_ID", cfg.get("agent_id", "muse-agent-local"))
        self.poll_interval = int(_env("POLL_INTERVAL", cfg.get("poll_interval", 30)))
        self.work_dir = Path(_env("WORK_DIR", cfg.get("work_dir", str(DEFAULT_WORK_DIR))))
        self.backup_enabled = bool(cfg.get("backup_enabled", True))
        self.backup_hour = int(cfg.get("backup_hour", 3))  # local time, 03:00
        if not self.agent_token:
            raise SystemExit("AGENT_TOKEN is required (env or config.json)")


class Agent:
    def __init__(self, cfg: Config):
        self.cfg = cfg
        self.inbox = cfg.work_dir / "inbox"
        self.backup_dir = cfg.work_dir / "backups"
        self.inbox.mkdir(parents=True, exist_ok=True)
        self.backup_dir.mkdir(parents=True, exist_ok=True)
        self.state_path = cfg.work_dir / "state.json"
        self.log_path = cfg.work_dir / "agent.log"
        self.state = self._load_state()
        self.client = httpx.Client(base_url=cfg.hub_url, timeout=30, trust_env=False,
                                   headers={"X-Agent-Token": cfg.agent_token})

    # ------------------------------------------------------------ helpers --
    def log(self, msg: str):
        line = f"{datetime.now().isoformat()} {msg}"
        print(line, flush=True)
        with open(self.log_path, "a", encoding="utf-8") as fh:
            fh.write(line + "\n")

    def _load_state(self) -> dict:
        if self.state_path.exists():
            try:
                return json.loads(self.state_path.read_text())
            except Exception:
                return {"claimed": {}, "last_backup": None}
        return {"claimed": {}, "last_backup": None}

    def _save_state(self):
        self.state_path.write_text(json.dumps(self.state, indent=2, ensure_ascii=False))

    # ------------------------------------------------------------ hub API --
    def heartbeat(self, current_task_id: str | None):
        try:
            self.client.post("/api/agent/heartbeat", json={
                "agent_id": self.cfg.agent_id, "status": "online",
                "current_task_id": current_task_id,
                "meta": {"version": "1.0.0", "work_dir": str(self.cfg.work_dir)},
            })
        except Exception as exc:
            self.log(f"heartbeat failed: {exc}")

    def next_task(self) -> dict | None:
        r = self.client.get("/api/agent/next-task")
        r.raise_for_status()
        return r.json().get("task")

    def get_task(self, task_id: str) -> dict:
        r = self.client.get(f"/api/tasks/{task_id}")
        r.raise_for_status()
        return r.json()

    def claim(self, task_id: str):
        r = self.client.post(f"/api/tasks/{task_id}/claim", json={"claimed_by": "muse"})
        r.raise_for_status()
        return r.json()

    def set_status(self, task_id: str, status: str):
        r = self.client.patch(f"/api/tasks/{task_id}", json={"status": status})
        r.raise_for_status()
        return r.json()

    def post_message(self, task_id: str, body: str, kind: str = "message"):
        r = self.client.post(f"/api/tasks/{task_id}/messages",
                             json={"author": "muse", "body": body, "kind": kind})
        r.raise_for_status()

    def download_artifact(self, task_id: str, artifact_id: str, dest: Path):
        with self.client.stream(
                "GET", f"/api/tasks/{task_id}/artifacts/{artifact_id}/download") as r:
            r.raise_for_status()
            with open(dest, "wb") as fh:
                for chunk in r.iter_bytes():
                    fh.write(chunk)

    def upload_result(self, task_id: str, path: Path):
        with open(path, "rb") as fh:
            r = self.client.post(
                f"/api/tasks/{task_id}/artifacts",
                data={"kind": "result", "uploaded_by": "muse"},
                files={"file": (path.name, fh, "application/octet-stream")},
            )
        r.raise_for_status()
        return r.json()

    # ------------------------------------------------------------ tasks ----
    def pickup(self):
        """Claim one new task and stage it in the local inbox."""
        task = self.next_task()
        if not task:
            return None
        task_id = task["task_id"]
        if task_id in self.state["claimed"]:
            return None  # dedup: already claimed by this agent
        self.claim(task_id)
        folder = self.inbox / task_id
        (folder / "refs").mkdir(parents=True, exist_ok=True)
        (folder / "results").mkdir(parents=True, exist_ok=True)
        full = self.get_task(task_id)
        arts = self.client.get(f"/api/tasks/{task_id}/artifacts").json()
        lines = [
            f"# 任务：{full['title']}",
            "",
            f"- task_id: `{task_id}`",
            f"- 优先级：{full['priority']}  状态：{full['status']}",
            "",
            "## 任务说明",
            full["description"] or "（无说明）",
            "",
            "## 对话记录",
        ]
        for m in full.get("conversation_history", []):
            lines.append(f"- [{m.get('author')}] {m.get('body')}")
        lines += ["", "## 参考文件（已下载到 refs/）"]
        for art in arts:
            if art["kind"] != "reference":
                continue
            dest = folder / "refs" / art["filename"]
            try:
                self.download_artifact(task_id, art["id"], dest)
                lines.append(f"- {art['filename']} （{art['size']} bytes，sha256 {art['sha256'][:12]}…）")
            except Exception as exc:
                lines.append(f"- {art['filename']} （下载失败：{exc}）")
                self.log(f"ref download failed for {task_id}/{art['filename']}: {exc}")
        lines += [
            "",
            "## 完成方式（给本地 Muse 会话）",
            "1. 按上面的任务说明执行；",
            "2. 把成果文件放进 results/ 文件夹；",
            "3. 写一个 RESULT.md（说明做了什么、文件清单、注意点）；",
            "4. 本 Agent 会自动把 results/ 和 RESULT.md 上传到中枢，并把任务改为待审核。",
        ]
        (folder / "TASK.md").write_text("\n".join(lines), encoding="utf-8")
        self.set_status(task_id, "working")
        self.state["claimed"][task_id] = {"title": full["title"],
                                          "claimed_at": datetime.now().isoformat()}
        self._save_state()
        self.log(f"claimed task {task_id}: {full['title']}")
        return task_id

    def check_results(self):
        """Upload finished work left by the local Muse session."""
        for task_id in list(self.state["claimed"]):
            folder = self.inbox / task_id
            result_md = folder / "RESULT.md"
            if not result_md.exists():
                continue
            # Respect hub-side pause/cancel first.
            try:
                task = self.get_task(task_id)
            except Exception as exc:
                self.log(f"status check failed for {task_id}: {exc}")
                continue
            if task.get("paused"):
                self.log(f"task {task_id} is paused on the hub; skipping upload")
                continue
            if task.get("status") == "failed":
                self.log(f"task {task_id} was cancelled on the hub; dropping local claim")
                self.state["claimed"].pop(task_id, None)
                self._save_state()
                continue
            results_dir = folder / "results"
            uploaded = []
            for path in sorted(results_dir.iterdir()) if results_dir.exists() else []:
                if path.is_file():
                    try:
                        self.upload_result(task_id, path)
                        uploaded.append(path.name)
                    except Exception as exc:
                        self.log(f"upload failed {task_id}/{path.name}: {exc}")
            try:
                self.upload_result(task_id, result_md)
                uploaded.append("RESULT.md")
            except Exception as exc:
                self.log(f"RESULT.md upload failed for {task_id}: {exc}")
            body = result_md.read_text(encoding="utf-8")
            try:
                self.post_message(task_id, f"小七已完成任务，成果如下：\n\n{body[:2000]}")
                self.set_status(task_id, "review")
            except Exception as exc:
                self.log(f"finalize failed for {task_id}: {exc}")
                continue
            self.log(f"task {task_id} finished, uploaded: {uploaded}")
            self.state["claimed"].pop(task_id, None)
            self._save_state()

    def check_remote_changes(self):
        """Drop local claims for tasks paused/cancelled on the hub."""
        for task_id in list(self.state["claimed"]):
            folder = self.inbox / task_id
            if (folder / "RESULT.md").exists():
                continue
            try:
                task = self.get_task(task_id)
            except Exception:
                continue
            if task.get("status") == "failed":
                self.log(f"task {task_id} cancelled on hub; dropping claim")
                self.state["claimed"].pop(task_id, None)
                self._save_state()

    # ------------------------------------------------------------ backup ---
    def maybe_backup(self):
        if not self.cfg.backup_enabled or not self.cfg.backup_token:
            return
        now = datetime.now()
        if now.hour != self.cfg.backup_hour:
            return
        if self.state.get("last_backup") == str(date.today()):
            return
        try:
            with httpx.Client(base_url=self.cfg.hub_url, timeout=120, trust_env=False,
                              headers={"X-Backup-Token": self.cfg.backup_token}) as c:
                r = c.post("/api/admin/backup")
                r.raise_for_status()
            fname = self.backup_dir / f"hub-backup-{now:%Y%m%d-%H%M%S}.sql"
            fname.write_bytes(r.content)
            # keep the last 14 backups
            old = sorted(self.backup_dir.glob("hub-backup-*"))
            for p in old[:-14]:
                p.unlink()
            self.state["last_backup"] = str(date.today())
            self._save_state()
            self.log(f"daily backup saved: {fname} ({len(r.content)} bytes)")
        except Exception as exc:
            self.log(f"daily backup failed: {exc}")

    # ------------------------------------------------------------ main loop
    def run_forever(self):
        self.log(f"muse-agent started (hub={self.cfg.hub_url}, id={self.cfg.agent_id})")
        while True:
            try:
                current = next(iter(self.state["claimed"]), None)
                self.heartbeat(current)
                self.maybe_backup()
                self.check_remote_changes()
                self.check_results()
                if len(self.state["claimed"]) < 3:  # max 3 concurrent tasks
                    self.pickup()
            except Exception:
                self.log("loop error:\n" + traceback.format_exc())
            time.sleep(self.cfg.poll_interval)


if __name__ == "__main__":
    try:
        cfg = Config()
    except SystemExit as exc:
        print(exc, file=sys.stderr)
        raise
    Agent(cfg).run_forever()

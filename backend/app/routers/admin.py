"""Admin endpoints: system status and backups.

Backups matter more than usual here: the Render free PostgreSQL expires
30 days after creation, so the daily backup + one-click restore flow is a
core feature, not an afterthought. The endpoint streams a pg_dump (or a
SQLite file copy in local dev) and the caller stores it off-server.
"""
import io
import os
import shutil
import subprocess
import tempfile
import time
from datetime import datetime, timezone

from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse
from sqlalchemy import text
from sqlalchemy.orm import Session

from .. import config
from ..database import engine, get_db
from ..deps import get_admin_or_backup_token, require_admin
from ..models import AgentHeartbeat, AuditLog, Task, User

router = APIRouter(prefix="/api/admin", tags=["admin"])
_STARTED_AT = time.time()


@router.get("/status")
def status(db: Session = Depends(get_db), user: User = Depends(require_admin)):
    by_status: dict[str, int] = {}
    for row in db.query(Task.status).all():
        by_status[row[0]] = by_status.get(row[0], 0) + 1
    agents = [
        {"agent_id": a.agent_id, "status": a.status,
         "current_task_id": a.current_task_id, "last_seen": a.last_seen}
        for a in db.query(AgentHeartbeat).all()
    ]
    db_size = None
    try:
        if config.DATABASE_URL.startswith("postgresql"):
            db_size = db.execute(text("SELECT pg_database_size(current_database())")).scalar()
    except Exception:
        db_size = None
    return {
        "ok": True,
        "version": "1.0.0",
        "database": "postgresql" if config.DATABASE_URL.startswith("postgresql") else "sqlite",
        "database_size_bytes": db_size,
        "tasks_total": db.query(Task).count(),
        "tasks_by_status": by_status,
        "agents_online": agents,
        "uptime_seconds": round(time.time() - _STARTED_AT, 1),
    }


@router.get("/audit")
def audit(limit: int = 100, db: Session = Depends(get_db),
          user: User = Depends(require_admin)):
    rows = (db.query(AuditLog).order_by(AuditLog.created_at.desc()).limit(min(limit, 500)).all())
    return [
        {"id": r.id, "actor": r.actor, "action": r.action, "task_id": r.task_id,
         "detail": r.detail, "created_at": r.created_at}
        for r in rows
    ]


def _dump_sqlite() -> bytes:
    url = config.DATABASE_URL
    path = url.removeprefix("sqlite:///")
    if not os.path.exists(path):
        raise FileNotFoundError("sqlite database file not found")
    with tempfile.NamedTemporaryFile(delete=False, suffix=".db") as tmp:
        tmp_path = tmp.name
    try:
        shutil.copyfile(path, tmp_path)
        with open(tmp_path, "rb") as fh:
            return fh.read()
    finally:
        os.unlink(tmp_path)


def _dump_postgres() -> bytes:
    """pg_dump to stdout. Requires pg_dump on PATH (Render provides it)."""
    result = subprocess.run(
        ["pg_dump", config.DATABASE_URL, "--no-owner", "--no-privileges"],
        capture_output=True, timeout=120,
    )
    if result.returncode != 0:
        raise RuntimeError(f"pg_dump failed: {result.stderr.decode()[:500]}")
    return result.stdout


@router.post("/backup")
def backup(db: Session = Depends(get_db),
           actor: str = Depends(get_admin_or_backup_token)):
    """Download a full database backup. Call daily (the free Render
    PostgreSQL expires after 30 days)."""
    if config.DATABASE_URL.startswith("postgresql"):
        data = _dump_postgres()
        filename = f"hub-backup-{datetime.now(timezone.utc):%Y%m%d-%H%M%S}.sql"
        media = "application/sql"
    else:
        data = _dump_sqlite()
        filename = f"hub-backup-{datetime.now(timezone.utc):%Y%m%d-%H%M%S}.db"
        media = "application/octet-stream"
    db.add(AuditLog(actor=actor, action="admin.backup", task_id=None,
                    detail={"bytes": len(data)}))
    db.commit()
    return StreamingResponse(
        io.BytesIO(data),
        media_type=media,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )

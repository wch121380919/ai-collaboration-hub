"""Muse Agent endpoints: heartbeat and next-task pickup.

The agent on the user's computer only ever calls OUT to this server. It
never opens any port on the user's computer. next-task only returns tasks
that are pending, not paused, and assigned to muse (or unassigned); claiming
is a separate step so two agents can never silently double-claim.
"""
from datetime import datetime, timezone

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import get_agent
from ..models import AgentHeartbeat, Task
from ..schemas import HeartbeatRequest, TaskOut

router = APIRouter(prefix="/api/agent", tags=["agent"])


@router.post("/heartbeat")
def heartbeat(payload: HeartbeatRequest, db: Session = Depends(get_db),
              agent: str = Depends(get_agent)):
    row = db.query(AgentHeartbeat).filter(AgentHeartbeat.agent_id == payload.agent_id).first()
    if row is None:
        row = AgentHeartbeat(agent_id=payload.agent_id)
        db.add(row)
    row.status = payload.status
    row.current_task_id = payload.current_task_id
    row.meta = payload.meta
    row.last_seen = datetime.now(timezone.utc)
    db.commit()
    return {"ok": True, "agent_id": payload.agent_id, "last_seen": row.last_seen}


@router.get("/next-task")
def next_task(db: Session = Depends(get_db), agent: str = Depends(get_agent)):
    """Oldest pending, unpaused task for Muse. Does NOT claim it."""
    task = (
        db.query(Task)
        .filter(Task.status == "pending", Task.paused.is_(False))
        .filter(Task.assigned_to.in_(["muse", "unassigned"]))
        .order_by(Task.created_at.asc())
        .first()
    )
    if task is None:
        return {"task": None}
    return {"task": TaskOut(
        task_id=task.id, title=task.title, description=task.description,
        status=task.status, priority=task.priority, assigned_to=task.assigned_to,
        created_by=task.created_by, paused=task.paused,
        created_at=task.created_at, updated_at=task.updated_at,
        reference_files=list(task.reference_files or []),
        result_files=list(task.result_files or []),
        conversation_history=list(task.conversation_history or []),
    )}

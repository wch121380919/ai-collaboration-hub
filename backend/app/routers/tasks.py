"""Task router: CRUD, claim, messages, artifacts, handoff, lifecycle.

Lifecycle (handoff section 3):
  pending -> claimed -> working -> waiting_gpt / waiting_muse -> review
  -> completed | failed. pause/resume/cancel/retry are explicit endpoints
  and are recorded in the audit log. A paused task keeps its status but
  refuses claim/next-task pickup until resumed.
"""
import hashlib
import mimetypes
import os
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile, status
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from .. import config
from ..database import get_db
from ..deps import Actor, get_actor, get_current_user
from ..models import Artifact, AuditLog, Message, Task, User
from ..schemas import (
    ArtifactOut, ClaimRequest, HandoffRequest, MessageCreate, MessageOut,
    TaskCreate, TaskOut, TaskUpdate,
)
from ..ws import manager

router = APIRouter(prefix="/api/tasks", tags=["tasks"])

VALID_TRANSITIONS = {
    "pending": {"claimed", "failed"},
    "claimed": {"working", "failed"},
    "working": {"waiting_gpt", "waiting_muse", "review", "completed", "failed"},
    "waiting_gpt": {"working", "review", "failed"},
    "waiting_muse": {"working", "review", "failed"},
    "review": {"working", "completed", "failed"},
    "completed": set(),
    "failed": {"pending"},  # retry returns a failed task to pending
}


def _task_out(task: Task) -> TaskOut:
    return TaskOut(
        task_id=task.id,
        title=task.title,
        description=task.description,
        status=task.status,
        priority=task.priority,
        assigned_to=task.assigned_to,
        created_by=task.created_by,
        paused=task.paused,
        created_at=task.created_at,
        updated_at=task.updated_at,
        reference_files=list(task.reference_files or []),
        result_files=list(task.result_files or []),
        conversation_history=list(task.conversation_history or []),
    )


def _audit(db: Session, actor: str, action: str, task_id: str | None, detail: dict):
    db.add(AuditLog(actor=actor, action=action, task_id=task_id, detail=detail))


async def _notify(event: str, task: Task, data: dict | None = None):
    await manager.broadcast(event, task.id, data or {"status": task.status})


def _append_history(task: Task, author: str, body: str):
    history = list(task.conversation_history or [])
    history.append({
        "author": author,
        "body": body,
        "created_at": datetime.now(timezone.utc).isoformat(),
    })
    task.conversation_history = history


@router.post("", response_model=TaskOut, status_code=status.HTTP_201_CREATED)
async def create_task(payload: TaskCreate, db: Session = Depends(get_db),
                      user: User = Depends(get_current_user)):
    if payload.priority not in ("low", "normal", "high", "urgent"):
        raise HTTPException(400, "invalid priority")
    if payload.assigned_to not in ("unassigned", "muse", "gpt", "user"):
        raise HTTPException(400, "invalid assigned_to")
    task = Task(title=payload.title, description=payload.description,
                priority=payload.priority, assigned_to=payload.assigned_to,
                created_by=user.username)
    db.add(task)
    db.flush()  # generate task.id before the audit row references it
    _audit(db, user.username, "task.create", task.id, {"title": task.title})
    db.commit()
    db.refresh(task)
    await _notify("task.created", task)
    return _task_out(task)


@router.get("", response_model=list[TaskOut])
def list_tasks(status: str | None = Query(default=None),
               assigned_to: str | None = Query(default=None),
               q: str | None = Query(default=None),
               limit: int = Query(default=50, le=200),
               offset: int = Query(default=0, ge=0),
               db: Session = Depends(get_db),
               actor: Actor = Depends(get_actor)):
    query = db.query(Task)
    if status:
        if status not in VALID_TRANSITIONS:
            raise HTTPException(400, "invalid status")
        query = query.filter(Task.status == status)
    if assigned_to:
        query = query.filter(Task.assigned_to == assigned_to)
    if q:
        like = f"%{q}%"
        query = query.filter((Task.title.like(like)) | (Task.description.like(like)))
    tasks = query.order_by(Task.updated_at.desc()).offset(offset).limit(limit).all()
    return [_task_out(t) for t in tasks]


@router.get("/{task_id}", response_model=TaskOut)
def get_task(task_id: str, db: Session = Depends(get_db),
             actor: Actor = Depends(get_actor)):
    task = db.query(Task).filter(Task.id == task_id).first()
    if not task:
        raise HTTPException(404, "task not found")
    return _task_out(task)


@router.patch("/{task_id}", response_model=TaskOut)
async def update_task(task_id: str, payload: TaskUpdate, db: Session = Depends(get_db),
                      actor: Actor = Depends(get_actor)):
    task = db.query(Task).filter(Task.id == task_id).first()
    if not task:
        raise HTTPException(404, "task not found")
    if payload.title is not None:
        task.title = payload.title
    if payload.description is not None:
        task.description = payload.description
    if payload.priority is not None:
        if payload.priority not in ("low", "normal", "high", "urgent"):
            raise HTTPException(400, "invalid priority")
        task.priority = payload.priority
    if payload.assigned_to is not None:
        if payload.assigned_to not in ("unassigned", "muse", "gpt", "user"):
            raise HTTPException(400, "invalid assigned_to")
        task.assigned_to = payload.assigned_to
    if payload.status is not None:
        if payload.status not in VALID_TRANSITIONS:
            raise HTTPException(400, "invalid status")
        allowed = VALID_TRANSITIONS.get(task.status, set())
        if payload.status not in allowed and payload.status != task.status:
            raise HTTPException(400, f"illegal transition {task.status} -> {payload.status}")
        task.status = payload.status
    _audit(db, actor.name, "task.update", task.id, {"status": task.status})
    db.commit()
    db.refresh(task)
    await _notify("task.updated", task)
    return _task_out(task)


@router.post("/{task_id}/claim", response_model=TaskOut)
async def claim_task(task_id: str, payload: ClaimRequest, db: Session = Depends(get_db),
                     actor: Actor = Depends(get_actor)):
    task = db.query(Task).filter(Task.id == task_id).first()
    if not task:
        raise HTTPException(404, "task not found")
    if task.paused:
        raise HTTPException(409, "task is paused")
    if task.status != "pending":
        raise HTTPException(409, f"task is {task.status}, cannot claim")
    if payload.claimed_by not in ("muse", "gpt", "user"):
        raise HTTPException(400, "invalid claimed_by")
    task.status = "claimed"
    task.assigned_to = payload.claimed_by
    _audit(db, payload.claimed_by, "task.claim", task.id, {})
    db.commit()
    db.refresh(task)
    await _notify("task.claimed", task, {"claimed_by": payload.claimed_by})
    return _task_out(task)


@router.post("/{task_id}/pause", response_model=TaskOut)
async def pause_task(task_id: str, db: Session = Depends(get_db),
                     user: User = Depends(get_current_user)):
    task = db.query(Task).filter(Task.id == task_id).first()
    if not task:
        raise HTTPException(404, "task not found")
    if task.status in ("completed", "failed"):
        raise HTTPException(409, f"cannot pause a {task.status} task")
    task.paused = True
    _audit(db, user.username, "task.pause", task.id, {})
    db.commit()
    db.refresh(task)
    await _notify("task.paused", task)
    return _task_out(task)


@router.post("/{task_id}/resume", response_model=TaskOut)
async def resume_task(task_id: str, db: Session = Depends(get_db),
                      user: User = Depends(get_current_user)):
    task = db.query(Task).filter(Task.id == task_id).first()
    if not task:
        raise HTTPException(404, "task not found")
    task.paused = False
    _audit(db, user.username, "task.resume", task.id, {})
    db.commit()
    db.refresh(task)
    await _notify("task.resumed", task)
    return _task_out(task)


@router.post("/{task_id}/cancel", response_model=TaskOut)
async def cancel_task(task_id: str, db: Session = Depends(get_db),
                      user: User = Depends(get_current_user)):
    task = db.query(Task).filter(Task.id == task_id).first()
    if not task:
        raise HTTPException(404, "task not found")
    if task.status in ("completed", "failed"):
        raise HTTPException(409, f"cannot cancel a {task.status} task")
    task.status = "failed"
    task.paused = False
    _audit(db, user.username, "task.cancel", task.id, {})
    db.commit()
    db.refresh(task)
    await _notify("task.cancelled", task)
    return _task_out(task)


@router.post("/{task_id}/retry", response_model=TaskOut)
async def retry_task(task_id: str, db: Session = Depends(get_db),
                     user: User = Depends(get_current_user)):
    task = db.query(Task).filter(Task.id == task_id).first()
    if not task:
        raise HTTPException(404, "task not found")
    if task.status != "failed":
        raise HTTPException(409, "only failed tasks can be retried")
    task.status = "pending"
    task.paused = False
    _audit(db, user.username, "task.retry", task.id, {})
    db.commit()
    db.refresh(task)
    await _notify("task.retried", task)
    return _task_out(task)


@router.post("/{task_id}/messages", response_model=MessageOut, status_code=201)
async def post_message(task_id: str, payload: MessageCreate, db: Session = Depends(get_db),
                       actor: Actor = Depends(get_actor)):
    task = db.query(Task).filter(Task.id == task_id).first()
    if not task:
        raise HTTPException(404, "task not found")
    if payload.author not in ("muse", "gpt", "user", "system"):
        raise HTTPException(400, "invalid author")
    if payload.kind not in ("message", "handoff", "note"):
        raise HTTPException(400, "invalid kind")
    msg = Message(task_id=task.id, author=payload.author, kind=payload.kind, body=payload.body)
    db.add(msg)
    _append_history(task, payload.author, payload.body)
    _audit(db, payload.author, "task.message", task.id, {"kind": payload.kind})
    db.commit()
    db.refresh(msg)
    await _notify("task.message", task, {"author": payload.author, "kind": payload.kind})
    return msg


@router.get("/{task_id}/messages", response_model=list[MessageOut])
def list_messages(task_id: str, limit: int = Query(default=100, le=500),
                  db: Session = Depends(get_db),
                  actor: Actor = Depends(get_actor)):
    task = db.query(Task).filter(Task.id == task_id).first()
    if not task:
        raise HTTPException(404, "task not found")
    msgs = (db.query(Message).filter(Message.task_id == task_id)
            .order_by(Message.created_at.asc()).limit(limit).all())
    return msgs


def _safe_filename(filename: str) -> str:
    name = os.path.basename(filename or "file")
    return "".join(c for c in name if c.isalnum() or c in ("-", "_", ".", " ")).strip() or "file"


@router.post("/{task_id}/artifacts", response_model=ArtifactOut, status_code=201)
async def upload_artifact(task_id: str, kind: str = Form(default="reference"),
                          uploaded_by: str = Form(default="user"),
                          file: UploadFile = File(...),
                          db: Session = Depends(get_db),
                          actor: Actor = Depends(get_actor)):
    task = db.query(Task).filter(Task.id == task_id).first()
    if not task:
        raise HTTPException(404, "task not found")
    if kind not in ("reference", "result"):
        raise HTTPException(400, "kind must be reference or result")
    filename = _safe_filename(file.filename)
    ext = os.path.splitext(filename)[1].lower()
    if ext not in config.ALLOWED_EXTENSIONS:
        raise HTTPException(400, f"file type {ext or '?'} is not allowed")
    data = await file.read()
    if len(data) > config.FILE_MAX_MB * 1024 * 1024:
        raise HTTPException(413, f"file exceeds {config.FILE_MAX_MB} MB limit")
    total = sum(a.size for a in task.artifacts) + len(data)
    if total > config.TASK_FILES_MAX_MB * 1024 * 1024:
        raise HTTPException(413, f"task file total exceeds {config.TASK_FILES_MAX_MB} MB")
    mime = file.content_type or mimetypes.guess_type(filename)[0] or "application/octet-stream"
    art = Artifact(task_id=task.id, filename=filename, mime=mime, size=len(data),
                   sha256=hashlib.sha256(data).hexdigest(), kind=kind,
                   uploaded_by=uploaded_by, data=data)
    db.add(art)
    db.flush()  # generate art.id before appending it to the task's file list
    ids = list(task.reference_files if kind == "reference" else task.result_files)
    ids.append(art.id)
    if kind == "reference":
        task.reference_files = ids
    else:
        task.result_files = ids
    _audit(db, uploaded_by, "task.artifact", task.id, {"filename": filename, "kind": kind})
    db.commit()
    db.refresh(art)
    await _notify("task.artifact", task, {"filename": filename, "kind": kind})
    return art


@router.get("/{task_id}/artifacts", response_model=list[ArtifactOut])
def list_artifacts(task_id: str, db: Session = Depends(get_db),
                   actor: Actor = Depends(get_actor)):
    task = db.query(Task).filter(Task.id == task_id).first()
    if not task:
        raise HTTPException(404, "task not found")
    return (db.query(Artifact).filter(Artifact.task_id == task_id)
            .order_by(Artifact.created_at.asc()).all())


@router.get("/{task_id}/artifacts/{artifact_id}/download")
def download_artifact(task_id: str, artifact_id: str, db: Session = Depends(get_db),
                      actor: Actor = Depends(get_actor)):
    art = (db.query(Artifact)
           .filter(Artifact.id == artifact_id, Artifact.task_id == task_id).first())
    if not art:
        raise HTTPException(404, "artifact not found")
    return StreamingResponse(
        iter([art.data]),
        media_type=art.mime,
        headers={
            "Content-Disposition": f'attachment; filename="{art.filename}"',
            "X-SHA256": art.sha256,
            "Content-Length": str(art.size),
        },
    )


@router.post("/{task_id}/handoff", response_model=TaskOut)
async def handoff(task_id: str, payload: HandoffRequest, db: Session = Depends(get_db),
                  actor: Actor = Depends(get_actor)):
    task = db.query(Task).filter(Task.id == task_id).first()
    if not task:
        raise HTTPException(404, "task not found")
    if payload.to not in ("gpt", "muse"):
        raise HTTPException(400, "handoff target must be gpt or muse")
    if task.status in ("completed", "failed"):
        raise HTTPException(409, f"cannot hand off a {task.status} task")
    task.status = "waiting_gpt" if payload.to == "gpt" else "waiting_muse"
    task.assigned_to = payload.to
    note = payload.note or f"handed off to {payload.to}"
    msg = Message(task_id=task.id, author="system", kind="handoff", body=note)
    db.add(msg)
    _append_history(task, "system", note)
    _audit(db, actor.name, "task.handoff", task.id, {"to": payload.to})
    db.commit()
    db.refresh(task)
    await _notify("task.handoff", task, {"to": payload.to})
    return _task_out(task)

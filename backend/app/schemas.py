"""Pydantic request/response schemas for the hub API."""
from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field

from .models import TASK_ASSIGNEES, TASK_PRIORITIES, TASK_STATUSES


class LoginRequest(BaseModel):
    username: str
    password: str


class LoginResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    username: str


class TaskCreate(BaseModel):
    title: str = Field(min_length=1, max_length=256)
    description: str = ""
    priority: str = "normal"
    assigned_to: str = "unassigned"


class TaskUpdate(BaseModel):
    title: str | None = None
    description: str | None = None
    priority: str | None = None
    assigned_to: str | None = None
    status: str | None = None


class TaskOut(BaseModel):
    task_id: str
    title: str
    description: str
    status: str
    priority: str
    assigned_to: str
    created_by: str
    paused: bool
    created_at: datetime
    updated_at: datetime
    reference_files: list[str] = []
    result_files: list[str] = []
    conversation_history: list[dict[str, Any]] = []

    model_config = {"from_attributes": True}


class MessageCreate(BaseModel):
    author: str = "user"
    body: str = Field(min_length=1)
    kind: str = "message"


class MessageOut(BaseModel):
    id: str
    task_id: str
    author: str
    kind: str
    body: str
    created_at: datetime

    model_config = {"from_attributes": True}


class ArtifactOut(BaseModel):
    id: str
    task_id: str
    filename: str
    mime: str
    size: int
    sha256: str
    kind: str
    uploaded_by: str
    created_at: datetime

    model_config = {"from_attributes": True}


class HandoffRequest(BaseModel):
    to: str  # "gpt" | "muse"
    note: str = ""


class ClaimRequest(BaseModel):
    claimed_by: str  # "muse" | "gpt" | "user"


class HeartbeatRequest(BaseModel):
    agent_id: str
    status: str = "online"
    current_task_id: str | None = None
    meta: dict[str, Any] = {}


class StatusOut(BaseModel):
    ok: bool
    version: str = "1.0.0"
    database: str
    tasks_total: int
    tasks_by_status: dict[str, int]
    agents_online: list[dict[str, Any]]
    uptime_seconds: float

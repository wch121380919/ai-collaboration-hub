"""SQLAlchemy models.

Files are stored in the database (LargeBinary) because the Render free tier
has no persistent disk. Every file row carries a sha256 so downloads can be
verified. No file is ever addressed by a filesystem path, which also removes
the path-traversal attack surface.
"""
import uuid
from datetime import datetime, timezone

from sqlalchemy import (
    JSON, Boolean, Column, DateTime, ForeignKey, Integer, LargeBinary,
    String, Text,
)
from sqlalchemy.orm import relationship

from .database import Base


def _now():
    # Naive UTC: SQLAlchemy DateTime columns (no timezone=True) return
    # naive datetimes from both SQLite and PostgreSQL, so all "now"
    # values in the app must be naive too, or comparisons raise TypeError.
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _uuid():
    return str(uuid.uuid4())


class User(Base):
    __tablename__ = "users"
    id = Column(String(36), primary_key=True, default=_uuid)
    username = Column(String(64), unique=True, nullable=False, index=True)
    password_hash = Column(String(256), nullable=False)
    salt = Column(String(64), nullable=False)
    role = Column(String(32), default="admin", nullable=False)
    created_at = Column(DateTime, default=_now, nullable=False)


TASK_STATUSES = [
    "pending", "claimed", "working", "waiting_gpt", "waiting_muse",
    "review", "completed", "failed",
]
TASK_PRIORITIES = ["low", "normal", "high", "urgent"]
TASK_ASSIGNEES = ["unassigned", "muse", "gpt", "user"]


class Task(Base):
    __tablename__ = "tasks"
    id = Column(String(36), primary_key=True, default=_uuid)
    title = Column(String(256), nullable=False)
    description = Column(Text, default="", nullable=False)
    status = Column(String(32), default="pending", nullable=False, index=True)
    priority = Column(String(16), default="normal", nullable=False)
    assigned_to = Column(String(32), default="unassigned", nullable=False, index=True)
    created_by = Column(String(64), default="user", nullable=False)
    paused = Column(Boolean, default=False, nullable=False)
    created_at = Column(DateTime, default=_now, nullable=False)
    updated_at = Column(DateTime, default=_now, onupdate=_now, nullable=False)
    # Denormalised mirrors of the related rows, kept for the API contract:
    # reference_files / result_files hold artifact ids, conversation_history
    # holds {author, body, created_at} entries appended on every message.
    reference_files = Column(JSON, default=list, nullable=False)
    result_files = Column(JSON, default=list, nullable=False)
    conversation_history = Column(JSON, default=list, nullable=False)

    messages = relationship("Message", back_populates="task", cascade="all, delete-orphan")
    artifacts = relationship("Artifact", back_populates="task", cascade="all, delete-orphan")


class Message(Base):
    __tablename__ = "messages"
    id = Column(String(36), primary_key=True, default=_uuid)
    task_id = Column(String(36), ForeignKey("tasks.id"), nullable=False, index=True)
    author = Column(String(32), nullable=False)  # muse | gpt | user | system
    kind = Column(String(32), default="message", nullable=False)  # message | handoff | note
    body = Column(Text, nullable=False)
    created_at = Column(DateTime, default=_now, nullable=False)

    task = relationship("Task", back_populates="messages")


class Artifact(Base):
    __tablename__ = "artifacts"
    id = Column(String(36), primary_key=True, default=_uuid)
    task_id = Column(String(36), ForeignKey("tasks.id"), nullable=False, index=True)
    filename = Column(String(256), nullable=False)
    mime = Column(String(128), default="application/octet-stream", nullable=False)
    size = Column(Integer, nullable=False)
    sha256 = Column(String(64), nullable=False)
    kind = Column(String(32), default="reference", nullable=False)  # reference | result
    uploaded_by = Column(String(64), default="user", nullable=False)
    data = Column(LargeBinary, nullable=False)
    created_at = Column(DateTime, default=_now, nullable=False)

    task = relationship("Task", back_populates="artifacts")


class AgentHeartbeat(Base):
    __tablename__ = "agent_heartbeats"
    agent_id = Column(String(64), primary_key=True)
    status = Column(String(32), default="online", nullable=False)
    current_task_id = Column(String(36), nullable=True)
    meta = Column(JSON, default=dict, nullable=False)
    last_seen = Column(DateTime, default=_now, onupdate=_now, nullable=False)


class OAuthClient(Base):
    """Dynamic client registration (RFC 7591) for ChatGPT's MCP plugin."""
    __tablename__ = "oauth_clients"
    client_id = Column(String(64), primary_key=True)
    redirect_uris = Column(JSON, default=list, nullable=False)
    created_at = Column(DateTime, default=_now, nullable=False)


class OAuthCode(Base):
    """Single-use authorization codes (PKCE S256 required)."""
    __tablename__ = "oauth_codes"
    code = Column(String(128), primary_key=True)
    client_id = Column(String(64), nullable=False)
    user_id = Column(String(36), nullable=False)
    redirect_uri = Column(String(512), nullable=False)
    code_challenge = Column(String(128), nullable=False)
    code_challenge_method = Column(String(16), default="S256", nullable=False)
    scope = Column(String(256), default="mcp", nullable=False)
    expires_at = Column(DateTime, nullable=False)
    used = Column(Boolean, default=False, nullable=False)


class OAuthToken(Base):
    """Opaque access / refresh tokens. Only sha256 hashes are stored."""
    __tablename__ = "oauth_tokens"
    id = Column(String(36), primary_key=True, default=_uuid)
    access_token_hash = Column(String(64), unique=True, nullable=False)
    refresh_token_hash = Column(String(64), unique=True, nullable=True)
    user_id = Column(String(36), nullable=False)
    client_id = Column(String(64), nullable=False)
    scope = Column(String(256), default="mcp", nullable=False)
    expires_at = Column(DateTime, nullable=False)
    refresh_expires_at = Column(DateTime, nullable=True)
    revoked = Column(Boolean, default=False, nullable=False)
    created_at = Column(DateTime, default=_now, nullable=False)


class AuditLog(Base):
    __tablename__ = "audit_log"
    id = Column(String(36), primary_key=True, default=_uuid)
    actor = Column(String(64), nullable=False)
    action = Column(String(128), nullable=False)
    task_id = Column(String(36), nullable=True)
    detail = Column(JSON, default=dict, nullable=False)
    created_at = Column(DateTime, default=_now, nullable=False)

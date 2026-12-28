"""Authentication dependencies.

Three credential types, kept separate on purpose (handoff section 8):
- User session: JWT Bearer (web UI).
- Muse Agent: static X-Agent-Token header (AGENT_TOKEN env).
- MCP service: static Authorization Bearer (MCP_TOKEN env) for
  server-to-server calls. ChatGPT itself authenticates to the MCP server
  with an OAuth access token issued by /oauth/*; the MCP server validates
  that token against the backend introspection endpoint.
"""
from fastapi import Depends, Header, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from . import config, security
from .database import get_db
from .models import User

_bearer = HTTPBearer(auto_error=False)


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer),
    db: Session = Depends(get_db),
) -> User:
    if credentials is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="missing token")
    payload = security.decode_jwt(credentials.credentials)
    if payload is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="invalid token")
    user = db.query(User).filter(User.username == payload.get("sub")).first()
    if user is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="unknown user")
    return user


def require_admin(user: User = Depends(get_current_user)) -> User:
    if user.role != "admin":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="admin only")
    return user


def get_agent(x_agent_token: str | None = Header(default=None)) -> str:
    """Muse Agent service credential. Returns the agent id placeholder."""
    if not config.AGENT_TOKEN:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                            detail="agent token not configured on server")
    if x_agent_token is None or not security.constant_time_equal(x_agent_token, config.AGENT_TOKEN):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="bad agent token")
    return "muse-agent"


def get_mcp_service(authorization: str | None = Header(default=None)) -> str:
    """MCP server service credential for server-to-server calls."""
    if not config.MCP_TOKEN:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                            detail="mcp token not configured on server")
    if authorization is None or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="missing bearer")
    token = authorization.removeprefix("Bearer ").strip()
    if not security.constant_time_equal(token, config.MCP_TOKEN):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="bad mcp token")
    return "mcp-server"


class Actor:
    """Who is calling: a logged-in user or the Muse Agent service."""
    def __init__(self, kind: str, name: str):
        self.kind = kind  # "user" | "agent"
        self.name = name


def get_actor(credentials: HTTPAuthorizationCredentials | None = Depends(_bearer),
              x_agent_token: str | None = Header(default=None),
              db: Session = Depends(get_db)) -> Actor:
    """Accept a user JWT, the Muse Agent service token, or the MCP service
    token (the MCP server acts on behalf of GPT, so its writes are
    authored by 'gpt')."""
    if credentials is not None:
        raw = credentials.credentials
        if config.MCP_TOKEN and security.constant_time_equal(raw, config.MCP_TOKEN):
            return Actor("mcp", "gpt")
        payload = security.decode_jwt(raw)
        if payload is not None:
            user = db.query(User).filter(User.username == payload.get("sub")).first()
            if user is not None:
                return Actor("user", user.username)
    if x_agent_token is not None and config.AGENT_TOKEN:
        if security.constant_time_equal(x_agent_token, config.AGENT_TOKEN):
            return Actor("agent", "muse")
    raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="unauthorized")


def get_admin_or_backup_token(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer),
    x_backup_token: str | None = Header(default=None),
    db: Session = Depends(get_db),
) -> str:
    """Admin JWT, or the dedicated BACKUP_TOKEN service credential.

    The daily backup needs a non-interactive credential because the free
    Render tier has no cron: the Muse Agent on the user's always-on
    computer calls /api/admin/backup with this token once a day and stores
    the file locally. The token can only trigger backups, nothing else.
    """
    if credentials is not None:
        payload = security.decode_jwt(credentials.credentials)
        if payload is not None:
            user = db.query(User).filter(User.username == payload.get("sub")).first()
            if user is not None and user.role == "admin":
                return user.username
    if (x_backup_token is not None and config.BACKUP_TOKEN
            and security.constant_time_equal(x_backup_token, config.BACKUP_TOKEN)):
        return "backup-service"
    raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="unauthorized")

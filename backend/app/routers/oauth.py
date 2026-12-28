"""Minimal OAuth 2.1 authorization server for ChatGPT's MCP plugin.

ChatGPT (Dec 2026) adds a custom MCP server at chatgpt.com/plugins with
auth mode OAuth / No authentication / OAuth-or-no-auth. It cannot present
an API key and does not support client-credentials grants, so a private
server needs real OAuth. This module implements the smallest compliant
subset:

- RFC 8414 authorization-server metadata
- RFC 7591 dynamic client registration (public clients, no secret)
- Authorization code flow with PKCE S256 (REQUIRED; ChatGPT refuses
  servers whose metadata omits S256)
- RFC 7662 token introspection for the MCP server
- Refresh tokens

The consent step reuses the hub admin login: the admin signs in with the
hub account and approves the client. No user passwords are ever sent to
ChatGPT or stored anywhere except the hub's own password hash.
"""
import base64
import hashlib
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy.orm import Session

from .. import config, security
from ..database import get_db
from ..deps import get_mcp_service
from ..models import OAuthClient, OAuthCode, OAuthToken, User

router = APIRouter(tags=["oauth"])

ISSUER = config.BACKEND_PUBLIC_URL.rstrip("/")
AUTH_URL = f"{ISSUER}/oauth/authorize"
TOKEN_URL = f"{ISSUER}/oauth/token"
REGISTER_URL = f"{ISSUER}/oauth/register"


def _utcnow():
    # Naive UTC (see models._now): DateTime columns return naive values.
    return datetime.now(timezone.utc).replace(tzinfo=None)


@router.get("/.well-known/oauth-authorization-server")
def oauth_metadata():
    return {
        "issuer": ISSUER,
        "authorization_endpoint": AUTH_URL,
        "token_endpoint": TOKEN_URL,
        "registration_endpoint": REGISTER_URL,
        "response_types_supported": ["code"],
        "grant_types_supported": ["authorization_code", "refresh_token"],
        "code_challenge_methods_supported": ["S256"],
        "scopes_supported": ["mcp"],
        "token_endpoint_auth_methods_supported": ["none"],
    }


@router.post("/oauth/register", status_code=201)
def register_client(payload: dict, db: Session = Depends(get_db)):
    redirect_uris = payload.get("redirect_uris")
    if not redirect_uris or not isinstance(redirect_uris, list):
        raise HTTPException(400, "redirect_uris is required")
    for uri in redirect_uris:
        if not (isinstance(uri, str) and uri.startswith("https://")):
            raise HTTPException(400, "redirect_uris must be https URLs")
    client_id = "mcp-" + security.new_token()[:24]
    db.add(OAuthClient(client_id=client_id, redirect_uris=redirect_uris))
    db.commit()
    return {
        "client_id": client_id,
        "redirect_uris": redirect_uris,
        "grant_types": ["authorization_code", "refresh_token"],
        "response_types": ["code"],
        "token_endpoint_auth_method": "none",
    }


_LOGIN_FORM = """<!doctype html><html><body>
<h2>授权 ChatGPT 访问协作中枢</h2>
<p>客户端 {client_id} 请求访问你的任务（scope: {scope}）。请使用中枢管理员账号登录并确认。</p>
<form method="post" action="/oauth/authorize">
<input type="hidden" name="client_id" value="{client_id}">
<input type="hidden" name="redirect_uri" value="{redirect_uri}">
<input type="hidden" name="code_challenge" value="{code_challenge}">
<input type="hidden" name="state" value="{state}">
<input type="hidden" name="scope" value="{scope}">
<label>用户名 <input name="username"></label><br>
<label>密码 <input type="password" name="password"></label><br>
<button type="submit" name="action" value="approve">登录并授权</button>
<button type="submit" name="action" value="deny">拒绝</button>
</form></body></html>"""


@router.get("/oauth/authorize", response_class=HTMLResponse)
def authorize_page(client_id: str, redirect_uri: str, code_challenge: str,
                   code_challenge_method: str = "S256", scope: str = "mcp",
                   state: str = "", db: Session = Depends(get_db)):
    client = db.query(OAuthClient).filter(OAuthClient.client_id == client_id).first()
    if client is None or redirect_uri not in (client.redirect_uris or []):
        raise HTTPException(400, "unknown client or redirect_uri")
    if code_challenge_method != "S256":
        raise HTTPException(400, "only PKCE S256 is supported")
    return _LOGIN_FORM.format(client_id=client_id, redirect_uri=redirect_uri,
                              code_challenge=code_challenge, state=state, scope=scope)


@router.post("/oauth/authorize")
def authorize_submit(client_id: str = Form(...), redirect_uri: str = Form(...),
                     code_challenge: str = Form(...), state: str = Form(""),
                     scope: str = Form("mcp"), username: str = Form(""),
                     password: str = Form(""), action: str = Form("approve"),
                     db: Session = Depends(get_db)):
    client = db.query(OAuthClient).filter(OAuthClient.client_id == client_id).first()
    if client is None or redirect_uri not in (client.redirect_uris or []):
        raise HTTPException(400, "unknown client or redirect_uri")
    sep = "&" if "?" in redirect_uri else "?"
    if action == "deny":
        return RedirectResponse(f"{redirect_uri}{sep}error=access_denied&state={state}",
                                status_code=302)
    user = db.query(User).filter(User.username == username).first()
    if user is None or not security.verify_password(password, user.salt, user.password_hash):
        raise HTTPException(401, "invalid hub credentials")
    code = security.new_token()
    db.add(OAuthCode(code=code, client_id=client_id, user_id=user.id,
                     redirect_uri=redirect_uri, code_challenge=code_challenge,
                     code_challenge_method="S256", scope=scope,
                     expires_at=_utcnow() + timedelta(minutes=10)))
    db.commit()
    return RedirectResponse(f"{redirect_uri}{sep}code={code}&state={state}", status_code=302)


def _issue_tokens(db: Session, user_id: str, client_id: str, scope: str):
    access = security.new_token()
    refresh = security.new_token()
    now = _utcnow()
    db.add(OAuthToken(
        access_token_hash=security.token_hash(access),
        refresh_token_hash=security.token_hash(refresh),
        user_id=user_id, client_id=client_id, scope=scope,
        expires_at=now + timedelta(hours=1),
        refresh_expires_at=now + timedelta(days=30),
    ))
    db.commit()
    return {
        "access_token": access,
        "token_type": "Bearer",
        "expires_in": 3600,
        "refresh_token": refresh,
        "scope": scope,
    }


@router.post("/oauth/token")
def token(grant_type: str = Form(...), code: str = Form(""),
          redirect_uri: str = Form(""), code_verifier: str = Form(""),
          refresh_token: str = Form(""), client_id: str = Form(""),
          db: Session = Depends(get_db)):
    if grant_type == "authorization_code":
        row = db.query(OAuthCode).filter(OAuthCode.code == code).first()
        if row is None or row.used or row.expires_at < _utcnow():
            raise HTTPException(400, "invalid or expired code")
        if row.redirect_uri != redirect_uri or row.client_id != client_id:
            raise HTTPException(400, "code does not match client/redirect")
        expected = base64.urlsafe_b64encode(
            hashlib.sha256(code_verifier.encode()).digest()).decode().rstrip("=")
        if not security.constant_time_equal(expected, row.code_challenge):
            raise HTTPException(400, "PKCE verification failed")
        row.used = True
        db.commit()
        return _issue_tokens(db, row.user_id, row.client_id, row.scope)
    if grant_type == "refresh_token":
        row = (db.query(OAuthToken)
               .filter(OAuthToken.refresh_token_hash == security.token_hash(refresh_token),
                       OAuthToken.revoked.is_(False)).first())
        if row is None or row.refresh_expires_at < _utcnow():
            raise HTTPException(400, "invalid or expired refresh token")
        row.revoked = True
        db.commit()
        return _issue_tokens(db, row.user_id, row.client_id, row.scope)
    raise HTTPException(400, "unsupported grant_type")


@router.post("/api/oauth/introspect")
def introspect(token: str = Form(...), db: Session = Depends(get_db),
               service: str = Depends(get_mcp_service)):
    """RFC 7662 introspection, used by the MCP server to validate the
    OAuth access tokens ChatGPT presents."""
    row = (db.query(OAuthToken)
           .filter(OAuthToken.access_token_hash == security.token_hash(token),
                   OAuthToken.revoked.is_(False)).first())
    if row is None or row.expires_at < _utcnow():
        return {"active": False}
    user = db.query(User).filter(User.id == row.user_id).first()
    return {
        "active": True,
        "scope": row.scope,
        "client_id": row.client_id,
        "username": user.username if user else None,
        "exp": int(row.expires_at.timestamp()),
    }

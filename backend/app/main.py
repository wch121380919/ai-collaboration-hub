"""Backend entrypoint: FastAPI app, CORS, rate limiting, routers, WS, seed."""
import os

from fastapi import Depends, FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware

from . import config, security
from .database import Base, SessionLocal, engine
from .deps import get_current_user
from .models import User
from .rate_limit import RateLimitMiddleware
from .routers import admin, agent, auth, oauth, tasks
from .ws import manager

app = FastAPI(title="AI Collaboration Hub", version="1.0.0")

app.add_middleware(RateLimitMiddleware)
if config.CORS_ORIGINS:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=config.CORS_ORIGINS,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

app.include_router(auth.router)
app.include_router(tasks.router)
app.include_router(agent.router)
app.include_router(admin.router)
app.include_router(oauth.router)


@app.on_event("startup")
def startup():
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        existing = db.query(User).filter(User.username == config.ADMIN_USERNAME).first()
        if existing is None:
            salt, digest = security.hash_password(config.ADMIN_PASSWORD)
            db.add(User(username=config.ADMIN_USERNAME, password_hash=digest,
                        salt=salt, role="admin"))
            db.commit()
            print(f"Seeded admin user '{config.ADMIN_USERNAME}'. "
                  "Change ADMIN_PASSWORD immediately if it is still the default.")
    finally:
        db.close()


@app.get("/healthz")
def healthz():
    return {"ok": True, "service": "hub-backend", "version": "1.0.0"}


@app.websocket("/ws/notifications")
async def notifications_ws(websocket: WebSocket, token: str = ""):
    payload = security.decode_jwt(token) if token else None
    if payload is None:
        await websocket.close(code=1008)
        return
    await manager.connect(websocket)
    try:
        while True:
            await websocket.receive_text()  # keep-alive pings from clients
    except WebSocketDisconnect:
        manager.disconnect(websocket)

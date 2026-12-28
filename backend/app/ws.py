"""WebSocket broadcast manager for real-time task notifications.

Clients connect to /ws/notifications with a JWT (?token=...). The server
pushes a JSON event whenever a task changes (created / updated / message /
artifact / handoff). No secrets are ever pushed over the socket.
"""
import json
from fastapi import WebSocket


class ConnectionManager:
    def __init__(self):
        self._clients: set[WebSocket] = set()

    async def connect(self, websocket: WebSocket):
        await websocket.accept()
        self._clients.add(websocket)

    def disconnect(self, websocket: WebSocket):
        self._clients.discard(websocket)

    async def broadcast(self, event: str, task_id: str | None, data: dict):
        payload = json.dumps({"event": event, "task_id": task_id, "data": data})
        dead = []
        for ws in list(self._clients):
            try:
                await ws.send_text(payload)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self.disconnect(ws)


manager = ConnectionManager()

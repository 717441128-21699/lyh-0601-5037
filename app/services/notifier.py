import json
from datetime import datetime
from typing import Dict, Set, Optional
from fastapi import WebSocket
from sqlalchemy.orm import Session
from app.models import Notification
from app.utils.enums import NotificationType, UserRole


class ConnectionManager:
    def __init__(self):
        self.active_connections: Dict[int, Set[WebSocket]] = {}

    async def connect(self, user_id: int, websocket: WebSocket):
        await websocket.accept()
        if user_id not in self.active_connections:
            self.active_connections[user_id] = set()
        self.active_connections[user_id].add(websocket)

    def disconnect(self, user_id: int, websocket: WebSocket):
        if user_id in self.active_connections:
            self.active_connections[user_id].discard(websocket)
            if not self.active_connections[user_id]:
                del self.active_connections[user_id]

    async def send_to_user(self, user_id: int, message: dict):
        if user_id in self.active_connections:
            dead = set()
            for ws in self.active_connections[user_id]:
                try:
                    await ws.send_text(json.dumps(message, ensure_ascii=False, default=str))
                except Exception:
                    dead.add(ws)
            self.active_connections[user_id] -= dead

    async def broadcast_to_role(self, db: Session, role: UserRole, message: dict):
        from app.models import User
        users = db.query(User).filter(User.role == role).all()
        for user in users:
            await self.send_to_user(user.id, message)


manager = ConnectionManager()


async def push_notification(
    db: Session,
    user_id: int,
    notif_type: NotificationType,
    title: str,
    content: str,
    related_id: Optional[int] = None,
):
    notification = Notification(
        user_id=user_id,
        type=notif_type,
        title=title,
        content=content,
        related_id=related_id,
    )
    db.add(notification)
    db.commit()
    db.refresh(notification)

    message = {
        "type": "notification",
        "notification_type": notif_type.value,
        "title": title,
        "content": content,
        "related_id": related_id,
        "created_at": str(datetime.utcnow()),
    }
    await manager.send_to_user(user_id, message)
    return notification


async def push_to_role(
    db: Session,
    role: UserRole,
    notif_type: NotificationType,
    title: str,
    content: str,
    related_id: Optional[int] = None,
):
    from app.models import User
    users = db.query(User).filter(User.role == role).all()
    notifications = []
    for user in users:
        n = await push_notification(db, user.id, notif_type, title, content, related_id)
        notifications.append(n)
    return notifications

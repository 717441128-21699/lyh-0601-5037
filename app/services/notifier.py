import json
from datetime import datetime
from typing import Dict, Set, Optional, List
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

    async def broadcast_to_roles(self, db: Session, roles: List[UserRole], message: dict):
        from app.models import User
        users = db.query(User).filter(User.role.in_(roles)).all()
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
        "notification_id": notification.id,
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


async def push_to_multiple_roles(
    db: Session,
    roles: list,
    notif_type: NotificationType,
    title: str,
    content: str,
    related_id: Optional[int] = None,
):
    notifications = []
    for role in roles:
        ns = await push_to_role(db, role, notif_type, title, content, related_id)
        notifications.extend(ns)
    return notifications


async def push_alert_status_update(db: Session, alert_id: int, status: str, extra: Optional[dict] = None):
    from app.models import HealthAlert
    alert = db.query(HealthAlert).filter(HealthAlert.id == alert_id).first()
    if not alert:
        return

    message = {
        "type": "alert_status_update",
        "alert_id": alert_id,
        "status": status,
        "urgency": alert.urgency.value,
        "livestock_id": alert.livestock_id,
        "updated_at": str(datetime.utcnow()),
    }
    if extra:
        message.update(extra)

    if alert.assigned_vet_id:
        await manager.send_to_user(alert.assigned_vet_id, message)
    if alert.escalated_to_id:
        await manager.send_to_user(alert.escalated_to_id, message)

    from app.models import User
    managers = db.query(User).filter(User.role == UserRole.FARM_MANAGER).all()
    breeders = db.query(User).filter(User.role == UserRole.BREEDER).all()
    for user in managers + breeders:
        await manager.send_to_user(user.id, message)


async def push_feeding_plan_update_to_ws(
    plan_id: int, action: str, version: int, **extra
):
    message = {
        "type": "feeding_plan_update",
        "plan_id": plan_id,
        "action": action,
        "version": version,
        "updated_at": str(datetime.utcnow()),
    }
    message.update(extra)
    await manager.broadcast_to_roles_default([UserRole.FARM_MANAGER, UserRole.BREEDER, UserRole.VET], message)


async def push_todo_update_to_ws(todo_id: int, action: str, status: str):
    message = {
        "type": "todo_update",
        "todo_id": todo_id,
        "action": action,
        "status": status,
        "updated_at": str(datetime.utcnow()),
    }
    await manager.broadcast_to_roles_default([UserRole.FARM_MANAGER, UserRole.BREEDER, UserRole.PROCUREMENT], message)


def broadcast_to_roles_default(self, roles: List[UserRole], message: dict):
    from app.models import User
    from app.database import SessionLocal
    db = SessionLocal()
    try:
        users = db.query(User).filter(User.role.in_(roles)).all()
        for user in users:
            import asyncio
            try:
                loop = asyncio.get_event_loop()
                if loop.is_running():
                    loop.create_task(self.send_to_user(user.id, message))
            except Exception:
                pass
    finally:
        db.close()


ConnectionManager.broadcast_to_roles_default = broadcast_to_roles_default

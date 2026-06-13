from datetime import datetime, timedelta
from typing import List, Optional
from sqlalchemy.orm import Session
from app.models import Todo, User, FeedInventory, VaccineInventory
from app.utils.enums import (
    TodoStatus, TodoCategory, UserRole, NotificationType,
    TodoCategory as TC, AlertUrgency, InventoryOperationType,
)
from app.services.notifier import push_notification, push_to_multiple_roles, push_todo_update_to_ws
from app.schemas import TodoCreate, TodoUpdate, TodoClose


def create_todo(db: Session, data: TodoCreate) -> Todo:
    todo = Todo(
        category=data.category,
        title=data.title,
        description=data.description,
        status=TodoStatus.PENDING,
        priority=data.priority,
        related_id=data.related_id,
        assignee_id=data.assignee_id,
        created_by_id=data.created_by_id,
        due_date=data.due_date,
    )
    db.add(todo)
    db.commit()
    db.refresh(todo)
    try:
        import asyncio
        try:
            loop = asyncio.get_event_loop()
            if loop.is_running():
                loop.create_task(push_todo_update_to_ws(todo.id, "created", TodoStatus.PENDING.value))
        except Exception:
            pass
    except Exception:
        pass
    return todo


def get_todo(db: Session, todo_id: int) -> Optional[Todo]:
    return db.query(Todo).filter(Todo.id == todo_id).first()


def list_todos(
    db: Session,
    status: Optional[TodoStatus] = None,
    category: Optional[TodoCategory] = None,
    assignee_id: Optional[int] = None,
    created_by_id: Optional[int] = None,
    limit: int = 100,
) -> List[Todo]:
    query = db.query(Todo)
    if status:
        query = query.filter(Todo.status == status)
    if category:
        query = query.filter(Todo.category == category)
    if assignee_id:
        query = query.filter(Todo.assignee_id == assignee_id)
    if created_by_id:
        query = query.filter(Todo.created_by_id == created_by_id)
    return query.order_by(Todo.created_at.desc()).limit(limit).all()


def update_todo(db: Session, todo_id: int, data: TodoUpdate) -> Optional[Todo]:
    todo = db.query(Todo).filter(Todo.id == todo_id).first()
    if not todo:
        return None
    for field, value in data.model_dump(exclude_unset=True).items():
        setattr(todo, field, value)
    if data.status and data.status.value == TodoStatus.COMPLETED.value:
        if not todo.completed_at:
            todo.completed_at = datetime.utcnow()
    db.commit()
    db.refresh(todo)
    try:
        import asyncio
        try:
            loop = asyncio.get_event_loop()
            if loop.is_running():
                loop.create_task(push_todo_update_to_ws(todo.id, "updated", todo.status.value))
        except Exception:
            pass
    except Exception:
        pass
    return todo


def close_todo(db: Session, todo_id: int, data: TodoClose) -> Optional[Todo]:
    todo = db.query(Todo).filter(Todo.id == todo_id).first()
    if not todo:
        return None
    todo.status = TodoStatus.CLOSED
    todo.closed_by_id = data.closed_by_id
    todo.closed_at = datetime.utcnow()
    todo.close_remark = data.close_remark
    if not todo.completed_at:
        todo.completed_at = datetime.utcnow()
    db.commit()
    db.refresh(todo)
    try:
        import asyncio
        try:
            loop = asyncio.get_event_loop()
            if loop.is_running():
                loop.create_task(push_todo_update_to_ws(todo.id, "closed", TodoStatus.CLOSED.value))
        except Exception:
            pass
    except Exception:
        pass
    return todo


def delete_todo(db: Session, todo_id: int) -> bool:
    todo = db.query(Todo).filter(Todo.id == todo_id).first()
    if not todo:
        return False
    db.delete(todo)
    db.commit()
    return True


async def check_low_stock_and_create_todos(db: Session) -> List[Todo]:
    created = []

    feeds = db.query(FeedInventory).all()
    for feed in feeds:
        if feed.stock_kg < feed.safety_stock_kg:
            existing = (
                db.query(Todo)
                .filter(
                    Todo.category == TodoCategory.FEED_RESTOCK,
                    Todo.related_id == feed.id,
                    Todo.status.in_([TodoStatus.PENDING, TodoStatus.IN_PROGRESS]),
                )
                .first()
            )
            if existing:
                continue

            shortage = feed.safety_stock_kg - feed.stock_kg
            procurement_users = db.query(User).filter(User.role == UserRole.PROCUREMENT).all()
            assignee = procurement_users[0] if procurement_users else None

            title = f"饲料库存不足 - {feed.name}"
            desc = (
                f"饲料[{feed.name}]当前库存{feed.stock_kg:.1f}kg，低于安全线{feed.safety_stock_kg:.1f}kg。"
                f"建议补充{shortage:.1f}kg以上。"
            )
            todo = Todo(
                category=TodoCategory.FEED_RESTOCK,
                title=title,
                description=desc,
                status=TodoStatus.PENDING,
                priority=AlertUrgency.HIGH if shortage > feed.safety_stock_kg else AlertUrgency.MEDIUM,
                related_id=feed.id,
                assignee_id=assignee.id if assignee else None,
                created_by_id=None,
                due_date=datetime.utcnow() + timedelta(days=7),
            )
            db.add(todo)
            created.append(todo)

            for pu in procurement_users:
                await push_notification(
                    db, pu.id, NotificationType.FEED_LOW_STOCK,
                    title, desc, feed.id,
                )
            await push_to_multiple_roles(
                db, [UserRole.FARM_MANAGER, UserRole.BREEDER],
                NotificationType.FEED_LOW_STOCK, title, desc, feed.id,
            )

    vaccines = db.query(VaccineInventory).filter(VaccineInventory.is_locked == False).all()
    for vaccine in vaccines:
        if vaccine.stock_doses < vaccine.safety_stock_doses:
            existing = (
                db.query(Todo)
                .filter(
                    Todo.category == TodoCategory.VACCINE_RESTOCK,
                    Todo.related_id == vaccine.id,
                    Todo.status.in_([TodoStatus.PENDING, TodoStatus.IN_PROGRESS]),
                )
                .first()
            )
            if existing:
                continue

            shortage = vaccine.safety_stock_doses - vaccine.stock_doses
            procurement_users = db.query(User).filter(User.role == UserRole.PROCUREMENT).all()
            assignee = procurement_users[0] if procurement_users else None

            title = f"疫苗库存不足 - {vaccine.name}"
            desc = (
                f"疫苗[{vaccine.name}]（适用{vaccine.applicable_breed.value}）"
                f"当前库存{vaccine.stock_doses}剂，低于安全线{vaccine.safety_stock_doses}剂。"
                f"建议补充{shortage}剂以上。"
            )
            todo = Todo(
                category=TodoCategory.VACCINE_RESTOCK,
                title=title,
                description=desc,
                status=TodoStatus.PENDING,
                priority=AlertUrgency.HIGH if shortage > vaccine.safety_stock_doses else AlertUrgency.MEDIUM,
                related_id=vaccine.id,
                assignee_id=assignee.id if assignee else None,
                created_by_id=None,
                due_date=datetime.utcnow() + timedelta(days=14),
            )
            db.add(todo)
            created.append(todo)

            for pu in procurement_users:
                await push_notification(
                    db, pu.id, NotificationType.VACCINE_LOW_STOCK,
                    title, desc, vaccine.id,
                )
            await push_to_multiple_roles(
                db, [UserRole.FARM_MANAGER, UserRole.VET],
                NotificationType.VACCINE_LOW_STOCK, title, desc, vaccine.id,
            )

    if created:
        db.commit()
        for t in created:
            db.refresh(t)
    return created

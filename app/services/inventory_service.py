from datetime import datetime, timedelta
from typing import List, Optional, Tuple
from sqlalchemy.orm import Session
from app.models import (
    FeedInventory, VaccineInventory, FeedInventoryLog, VaccineInventoryLog,
    User,
)
from app.utils.enums import (
    InventoryOperationType, UserRole, NotificationType, AlertUrgency,
)
from app.services.notifier import push_to_multiple_roles


def add_feed_inventory_log(
    db: Session,
    feed_id: int,
    operation_type: InventoryOperationType,
    quantity_kg: float,
    before_stock: float,
    after_stock: float,
    reference_type: Optional[str] = None,
    reference_id: Optional[int] = None,
    operator_id: Optional[int] = None,
    remark: Optional[str] = None,
) -> FeedInventoryLog:
    log = FeedInventoryLog(
        feed_id=feed_id,
        operation_type=operation_type,
        quantity_kg=quantity_kg,
        before_stock_kg=before_stock,
        after_stock_kg=after_stock,
        reference_type=reference_type,
        reference_id=reference_id,
        operator_id=operator_id,
        remark=remark,
    )
    db.add(log)
    db.flush()
    return log


def add_vaccine_inventory_log(
    db: Session,
    vaccine_id: int,
    operation_type: InventoryOperationType,
    quantity_doses: int,
    before_stock: int,
    after_stock: int,
    locked: bool = False,
    reference_type: Optional[str] = None,
    reference_id: Optional[int] = None,
    operator_id: Optional[int] = None,
    remark: Optional[str] = None,
) -> VaccineInventoryLog:
    log = VaccineInventoryLog(
        vaccine_id=vaccine_id,
        operation_type=operation_type,
        quantity_doses=quantity_doses,
        before_stock_doses=before_stock,
        after_stock_doses=after_stock,
        locked=locked,
        reference_type=reference_type,
        reference_id=reference_id,
        operator_id=operator_id,
        remark=remark,
    )
    db.add(log)
    db.flush()
    return log


def restock_feed(
    db: Session,
    feed_id: int,
    quantity_kg: float,
    operator_id: Optional[int] = None,
    remark: Optional[str] = None,
) -> Optional[FeedInventory]:
    feed = db.query(FeedInventory).filter(FeedInventory.id == feed_id).first()
    if not feed:
        return None
    before = feed.stock_kg
    feed.stock_kg += quantity_kg
    after = feed.stock_kg
    add_feed_inventory_log(
        db, feed_id, InventoryOperationType.RESTOCK,
        quantity_kg, before, after,
        reference_type="manual_restock",
        operator_id=operator_id,
        remark=remark or f"人工补充库存{quantity_kg}kg",
    )
    db.commit()
    db.refresh(feed)
    return feed


def restock_vaccine(
    db: Session,
    vaccine_id: int,
    quantity_doses: int,
    operator_id: Optional[int] = None,
    remark: Optional[str] = None,
) -> Optional[VaccineInventory]:
    vaccine = db.query(VaccineInventory).filter(VaccineInventory.id == vaccine_id).first()
    if not vaccine:
        return None
    before = vaccine.stock_doses
    vaccine.stock_doses += quantity_doses
    after = vaccine.stock_doses
    add_vaccine_inventory_log(
        db, vaccine_id, InventoryOperationType.RESTOCK,
        quantity_doses, before, after,
        reference_type="manual_restock",
        operator_id=operator_id,
        remark=remark or f"人工补充库存{quantity_doses}剂",
    )
    db.commit()
    db.refresh(vaccine)
    return vaccine


def lock_vaccine_inventory(
    db: Session,
    vaccine_id: int,
    reference_type: Optional[str] = None,
    reference_id: Optional[int] = None,
    operator_id: Optional[int] = None,
) -> Optional[VaccineInventory]:
    vaccine = db.query(VaccineInventory).filter(VaccineInventory.id == vaccine_id).first()
    if not vaccine:
        return None
    before = vaccine.stock_doses
    vaccine.is_locked = True
    after = vaccine.stock_doses
    add_vaccine_inventory_log(
        db, vaccine_id, InventoryOperationType.LOCK,
        0, before, after,
        locked=True,
        reference_type=reference_type or "restock_request",
        reference_id=reference_id,
        operator_id=operator_id,
        remark="疫苗库存锁定，等待补货到达",
    )
    db.commit()
    db.refresh(vaccine)
    return vaccine


def unlock_vaccine_inventory(
    db: Session,
    vaccine_id: int,
    restock_quantity: int,
    reference_type: Optional[str] = None,
    reference_id: Optional[int] = None,
    operator_id: Optional[int] = None,
) -> Optional[VaccineInventory]:
    vaccine = db.query(VaccineInventory).filter(VaccineInventory.id == vaccine_id).first()
    if not vaccine:
        return None
    before = vaccine.stock_doses
    vaccine.is_locked = False
    vaccine.stock_doses += restock_quantity
    after = vaccine.stock_doses

    add_vaccine_inventory_log(
        db, vaccine_id, InventoryOperationType.RESTOCK,
        restock_quantity, before, before + restock_quantity,
        reference_type=reference_type or "restock_request",
        reference_id=reference_id,
        operator_id=operator_id,
        remark=f"补货入库{restock_quantity}剂",
    )
    add_vaccine_inventory_log(
        db, vaccine_id, InventoryOperationType.UNLOCK,
        0, before + restock_quantity, after,
        locked=False,
        reference_type=reference_type or "restock_request",
        reference_id=reference_id,
        operator_id=operator_id,
        remark="疫苗库存解锁",
    )
    db.commit()
    db.refresh(vaccine)
    return vaccine


def list_feed_logs(
    db: Session,
    feed_id: Optional[int] = None,
    operation_type: Optional[InventoryOperationType] = None,
    limit: int = 100,
) -> List[FeedInventoryLog]:
    query = db.query(FeedInventoryLog)
    if feed_id:
        query = query.filter(FeedInventoryLog.feed_id == feed_id)
    if operation_type:
        query = query.filter(FeedInventoryLog.operation_type == operation_type)
    return query.order_by(FeedInventoryLog.created_at.desc()).limit(limit).all()


def list_vaccine_logs(
    db: Session,
    vaccine_id: Optional[int] = None,
    operation_type: Optional[InventoryOperationType] = None,
    limit: int = 100,
) -> List[VaccineInventoryLog]:
    query = db.query(VaccineInventoryLog)
    if vaccine_id:
        query = query.filter(VaccineInventoryLog.vaccine_id == vaccine_id)
    if operation_type:
        query = query.filter(VaccineInventoryLog.operation_type == operation_type)
    return query.order_by(VaccineInventoryLog.created_at.desc()).limit(limit).all()

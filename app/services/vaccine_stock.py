from datetime import datetime
from typing import List, Optional
from sqlalchemy.orm import Session
from app.models import (
    VaccineInventory, VaccineRestockRequest, User, VaccineInventoryLog,
)
from app.utils.enums import (
    VaccineRequestStatus, UserRole, NotificationType,
    InventoryOperationType,
)
from app.services.notifier import push_notification, push_to_role
from app.services.inventory_service import (
    add_vaccine_inventory_log, restock_vaccine as svc_restock_vaccine,
    lock_vaccine_inventory as svc_lock_vaccine,
    unlock_vaccine_inventory as svc_unlock_vaccine,
)


async def check_vaccine_stock_and_reorder(db: Session) -> List[VaccineRestockRequest]:
    vaccines = db.query(VaccineInventory).all()
    requests = []

    for vaccine in vaccines:
        if vaccine.stock_doses <= vaccine.safety_stock_doses and not vaccine.is_locked:
            existing_pending = (
                db.query(VaccineRestockRequest)
                .filter(
                    VaccineRestockRequest.vaccine_id == vaccine.id,
                    VaccineRestockRequest.status.in_([
                        VaccineRequestStatus.PENDING,
                        VaccineRequestStatus.APPROVED,
                    ]),
                )
                .first()
            )
            if existing_pending:
                continue

            reorder_doses = vaccine.safety_stock_doses * 3

            request = VaccineRestockRequest(
                vaccine_id=vaccine.id,
                requested_doses=reorder_doses,
                status=VaccineRequestStatus.PENDING,
                notes=f"疫苗[{vaccine.name}]库存{vaccine.stock_doses}剂低于安全线{vaccine.safety_stock_doses}剂，自动生成补货申请",
            )
            db.add(request)

            await push_to_role(
                db, UserRole.FARM_MANAGER, NotificationType.VACCINE_LOW_STOCK,
                f"疫苗库存低于安全线 - {vaccine.name}",
                f"疫苗[{vaccine.name}]库存{vaccine.stock_doses}剂，安全线{vaccine.safety_stock_doses}剂，已自动生成补货申请",
                request.id,
            )

            requests.append(request)

    if requests:
        db.commit()

    return requests


async def approve_restock_request(
    db: Session, request_id: int, approved_by: int, action: str
) -> Optional[VaccineRestockRequest]:
    request = db.query(VaccineRestockRequest).filter(VaccineRestockRequest.id == request_id).first()
    if not request:
        return None

    if request.status != VaccineRequestStatus.PENDING:
        return None

    if action == "approve":
        request.status = VaccineRequestStatus.APPROVED
        request.approved_by = approved_by
        request.approved_at = datetime.utcnow()

        vaccine = db.query(VaccineInventory).filter(VaccineInventory.id == request.vaccine_id).first()
        if vaccine:
            svc_lock_vaccine(
                db, vaccine.id,
                reference_type="restock_request",
                reference_id=request.id,
                operator_id=approved_by,
            )

        db.commit()
        db.refresh(request)

        await push_to_role(
            db, UserRole.PROCUREMENT, NotificationType.VACCINE_LOW_STOCK,
            f"疫苗补货申请已审批 - {vaccine.name if vaccine else ''}",
            f"补货申请#{request.id}已审批通过，需采购{request.requested_doses}剂，请尽快采购",
            request.id,
        )

        await push_notification(
            db, approved_by, NotificationType.VACCINE_LOW_STOCK,
            f"疫苗出库已锁定 - {vaccine.name if vaccine else ''}",
            f"补货申请#{request.id}审批后，疫苗出库已锁定，等待补货完成",
            request.id,
        )

    elif action == "reject":
        request.status = VaccineRequestStatus.REJECTED
        request.approved_by = approved_by
        request.approved_at = datetime.utcnow()
        db.commit()
        db.refresh(request)

    return request


async def complete_restock(db: Session, request_id: int, received_doses: int, operator_id: Optional[int] = None) -> Optional[VaccineInventory]:
    request = db.query(VaccineRestockRequest).filter(VaccineRestockRequest.id == request_id).first()
    if not request:
        return None

    vaccine = db.query(VaccineInventory).filter(VaccineInventory.id == request.vaccine_id).first()
    if not vaccine:
        return None

    before = vaccine.stock_doses
    vaccine = svc_unlock_vaccine(
        db, vaccine.id,
        restock_quantity=received_doses,
        reference_type="restock_request",
        reference_id=request.id,
        operator_id=operator_id,
    )
    request.status = VaccineRequestStatus.LOCKED

    db.commit()
    db.refresh(vaccine)

    await push_to_role(
        db, UserRole.VET, NotificationType.VACCINE_LOW_STOCK,
        f"疫苗补货完成 - {vaccine.name}",
        f"疫苗[{vaccine.name}]已补货{received_doses}剂，当前库存{vaccine.stock_doses}剂，出库已解锁",
        vaccine.id,
    )

    return vaccine


def can_dispense_vaccine(db: Session, vaccine_id: int, doses: int) -> bool:
    vaccine = db.query(VaccineInventory).filter(VaccineInventory.id == vaccine_id).first()
    if not vaccine:
        return False
    if vaccine.is_locked:
        return False
    if vaccine.stock_doses < doses:
        return False
    return True


def dispense_vaccine(db: Session, vaccine_id: int, doses: int, operator_id: Optional[int] = None, vet_id: Optional[int] = None, livestock_id: Optional[int] = None) -> Optional[VaccineInventory]:
    vaccine = db.query(VaccineInventory).filter(VaccineInventory.id == vaccine_id).first()
    if not vaccine or vaccine.stock_doses < doses or vaccine.is_locked:
        return None
    before = vaccine.stock_doses
    vaccine.stock_doses -= doses
    after = vaccine.stock_doses
    remark_parts = []
    if vet_id:
        remark_parts.append(f"兽医ID#{vet_id}")
    if livestock_id:
        remark_parts.append(f"牲畜ID#{livestock_id}")
    add_vaccine_inventory_log(
        db, vaccine_id, InventoryOperationType.CONSUME,
        doses, before, after,
        reference_type="vaccination",
        operator_id=operator_id or vet_id,
        remark="疫苗接种消耗" + ("，" + "、".join(remark_parts) if remark_parts else ""),
    )
    db.commit()
    db.refresh(vaccine)
    return vaccine

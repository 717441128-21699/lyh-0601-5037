from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from app.database import get_db
from app.models import (
    VaccineInventory, VaccineRestockRequest, VaccinationRecord,
)
from app.schemas import (
    VaccineInventoryCreate, VaccineInventoryOut,
    VaccineRestockRequestCreate, VaccineRestockRequestOut,
    VaccineRestockApprove,
    VaccinationRecordCreate, VaccinationRecordOut,
)
from app.services.vaccine_stock import (
    check_vaccine_stock_and_reorder, approve_restock_request,
    complete_restock, can_dispense_vaccine, dispense_vaccine,
)
from app.utils.enums import UserRole, VaccineRequestStatus

router = APIRouter(prefix="/vaccine", tags=["疫苗库存"])


@router.post("/inventory", response_model=VaccineInventoryOut, summary="添加疫苗库存")
def create_vaccine(data: VaccineInventoryCreate, db: Session = Depends(get_db)):
    vaccine = VaccineInventory(**data.model_dump())
    db.add(vaccine)
    db.commit()
    db.refresh(vaccine)
    return vaccine


@router.get("/inventory", response_model=List[VaccineInventoryOut], summary="查询疫苗库存列表")
def list_vaccines(db: Session = Depends(get_db)):
    return db.query(VaccineInventory).all()


@router.get("/inventory/{vaccine_id}", response_model=VaccineInventoryOut, summary="查询疫苗库存详情")
def get_vaccine(vaccine_id: int, db: Session = Depends(get_db)):
    vaccine = db.query(VaccineInventory).filter(VaccineInventory.id == vaccine_id).first()
    if not vaccine:
        raise HTTPException(status_code=404, detail="疫苗不存在")
    return vaccine


@router.post("/inventory/check-stock", summary="检查疫苗库存并自动生成补货申请")
async def check_stock(db: Session = Depends(get_db)):
    requests = await check_vaccine_stock_and_reorder(db)
    return {
        "restock_requests_generated": len(requests),
        "details": [
            {
                "id": r.id,
                "vaccine_id": r.vaccine_id,
                "requested_doses": r.requested_doses,
                "status": r.status.value,
            }
            for r in requests
        ],
    }


router_restock = APIRouter(prefix="/vaccine-restock", tags=["疫苗补货"])


@router_restock.post("/", response_model=VaccineRestockRequestOut, summary="手动创建疫苗补货申请")
async def create_restock_request(data: VaccineRestockRequestCreate, db: Session = Depends(get_db)):
    vaccine = db.query(VaccineInventory).filter(VaccineInventory.id == data.vaccine_id).first()
    if not vaccine:
        raise HTTPException(status_code=404, detail="疫苗不存在")

    request = VaccineRestockRequest(**data.model_dump())
    db.add(request)
    db.commit()
    db.refresh(request)
    return request


@router_restock.get("/", response_model=List[VaccineRestockRequestOut], summary="查询补货申请列表")
def list_restock_requests(
    status: Optional[str] = None,
    db: Session = Depends(get_db),
):
    query = db.query(VaccineRestockRequest)
    if status:
        query = query.filter(VaccineRestockRequest.status == status)
    return query.order_by(VaccineRestockRequest.created_at.desc()).all()


@router_restock.put("/{request_id}/approve", summary="审批疫苗补货申请")
async def approve_request(
    request_id: int, data: VaccineRestockApprove, db: Session = Depends(get_db)
):
    result = await approve_restock_request(db, request_id, data.approved_by, data.action)
    if not result:
        raise HTTPException(status_code=400, detail="补货申请不存在或已处理")
    return {
        "id": result.id,
        "status": result.status.value,
        "approved_by": result.approved_by,
        "approved_at": result.approved_at,
    }


@router_restock.put("/{request_id}/complete", summary="补货完成入库并解锁出库")
async def complete_restock_endpoint(
    request_id: int, received_doses: int, db: Session = Depends(get_db)
):
    vaccine = await complete_restock(db, request_id, received_doses)
    if not vaccine:
        raise HTTPException(status_code=400, detail="补货申请不存在或疫苗不存在")
    return {
        "vaccine_id": vaccine.id,
        "name": vaccine.name,
        "stock_doses": vaccine.stock_doses,
        "is_locked": vaccine.is_locked,
    }


router_vaccination = APIRouter(prefix="/vaccination", tags=["疫苗接种"])


@router_vaccination.post("/", response_model=VaccinationRecordOut, summary="提交疫苗接种记录")
async def create_vaccination(data: VaccinationRecordCreate, db: Session = Depends(get_db)):
    if not can_dispense_vaccine(db, data.vaccine_id, 1):
        vaccine = db.query(VaccineInventory).filter(VaccineInventory.id == data.vaccine_id).first()
        if vaccine and vaccine.is_locked:
            raise HTTPException(status_code=400, detail="疫苗出库已锁定，无法接种")
        raise HTTPException(status_code=400, detail="疫苗库存不足，无法接种")

    vaccine = dispense_vaccine(db, data.vaccine_id, 1)
    if not vaccine:
        raise HTTPException(status_code=400, detail="疫苗出库失败")

    record = VaccinationRecord(**data.model_dump())
    db.add(record)
    db.commit()
    db.refresh(record)

    await check_vaccine_stock_and_reorder(db)

    return record


@router_vaccination.get("/{livestock_id}", response_model=List[VaccinationRecordOut], summary="查询牲畜疫苗接种记录")
def list_vaccinations(livestock_id: int, db: Session = Depends(get_db)):
    return (
        db.query(VaccinationRecord)
        .filter(VaccinationRecord.livestock_id == livestock_id)
        .order_by(VaccinationRecord.vaccination_date.desc())
        .all()
    )

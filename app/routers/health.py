from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session
from app.database import get_db
from app.models import HealthRecord, HealthAlert, Livestock, VaccinationRecord
from app.schemas import (
    HealthRecordCreate, HealthRecordOut, HealthRecordDetailOut,
    HealthAlertOut, HealthAlertDetailOut, AlertResolveRequest, AlertEscalateCheckResult,
    AlertActionRequest, AlertTransferRequest, HealthAlertCreate,
)
from app.services.health_alert import (
    create_health_alert, create_manual_health_alert, get_previous_health_records,
    get_vaccination_history, escalate_overdue_alerts, resolve_alert,
    accept_alert, start_processing_alert, transfer_alert,
    get_alert_detail, list_alerts as svc_list_alerts,
)
from app.utils.enums import AlertStatus, AlertUrgency

router = APIRouter(prefix="/health", tags=["健康检查"])


@router.post("/records", response_model=HealthRecordOut, summary="提交健康检查记录")
async def create_health_record(data: HealthRecordCreate, db: Session = Depends(get_db)):
    livestock = db.query(Livestock).filter(Livestock.id == data.livestock_id).first()
    if not livestock:
        raise HTTPException(status_code=404, detail="牲畜不存在")

    record = HealthRecord(**data.model_dump())
    db.add(record)
    db.commit()
    db.refresh(record)

    alert = await create_health_alert(db, record, livestock)

    return record


@router.get("/records/{livestock_id}", response_model=HealthRecordDetailOut, summary="查询牲畜健康记录（含既往病史和疫苗接种）")
def get_health_record_detail(livestock_id: int, db: Session = Depends(get_db)):
    livestock = db.query(Livestock).filter(Livestock.id == livestock_id).first()
    if not livestock:
        raise HTTPException(status_code=404, detail="牲畜不存在")

    latest = (
        db.query(HealthRecord)
        .filter(HealthRecord.livestock_id == livestock_id)
        .order_by(HealthRecord.check_date.desc())
        .first()
    )
    if not latest:
        raise HTTPException(status_code=404, detail="暂无健康检查记录")

    previous = get_previous_health_records(db, livestock_id, limit=5)
    vaccinations = get_vaccination_history(db, livestock_id)

    return HealthRecordDetailOut(
        **{c.name: getattr(latest, c.name) for c in latest.__table__.columns},
        previous_records=previous[1:],
        vaccination_history=vaccinations,
    )


@router.get("/records", response_model=List[HealthRecordOut], summary="查询所有健康检查记录")
def list_health_records(
    livestock_id: Optional[int] = None,
    result: Optional[str] = None,
    db: Session = Depends(get_db),
):
    query = db.query(HealthRecord)
    if livestock_id:
        query = query.filter(HealthRecord.livestock_id == livestock_id)
    if result:
        query = query.filter(HealthRecord.result == result)
    return query.order_by(HealthRecord.check_date.desc()).all()


router_alert = APIRouter(prefix="/health-alert", tags=["健康预警"])


@router_alert.post("/", response_model=HealthAlertOut, summary="手动创建健康预警")
async def create_alert_endpoint(data: HealthAlertCreate, db: Session = Depends(get_db)):
    alert = await create_manual_health_alert(db, data)
    if not alert:
        raise HTTPException(status_code=404, detail="牲畜不存在或创建失败")
    return alert


@router_alert.get("/", response_model=List[HealthAlertOut], summary="查询预警工单列表")
def list_alerts(
    status: Optional[AlertStatus] = Query(None),
    urgency: Optional[AlertUrgency] = Query(None),
    vet_id: Optional[int] = Query(None),
    db: Session = Depends(get_db),
):
    return svc_list_alerts(db, status=status, urgency=urgency, vet_id=vet_id)


@router_alert.get("/{alert_id}", response_model=HealthAlertDetailOut, summary="查询预警工单详情(含时间线)")
def get_alert_endpoint(alert_id: int, db: Session = Depends(get_db)):
    alert = get_alert_detail(db, alert_id)
    if not alert:
        raise HTTPException(status_code=404, detail="预警工单不存在")
    return alert


@router_alert.put("/{alert_id}/accept", response_model=HealthAlertOut, summary="兽医接单")
async def accept_alert_endpoint(alert_id: int, data: AlertActionRequest, db: Session = Depends(get_db)):
    alert = await accept_alert(db, alert_id, data.operator_id)
    if not alert:
        raise HTTPException(status_code=404, detail="预警工单不存在或不允许接单")
    return alert


@router_alert.put("/{alert_id}/processing", response_model=HealthAlertOut, summary="标记为处理中")
async def processing_alert_endpoint(alert_id: int, data: AlertActionRequest, db: Session = Depends(get_db)):
    alert = await start_processing_alert(db, alert_id, data.operator_id, notes=data.notes)
    if not alert:
        raise HTTPException(status_code=404, detail="预警工单不存在")
    return alert


@router_alert.put("/{alert_id}/transfer", response_model=HealthAlertOut, summary="转派工单给其他兽医")
async def transfer_alert_endpoint(alert_id: int, data: AlertTransferRequest, db: Session = Depends(get_db)):
    alert = await transfer_alert(db, alert_id, data.from_vet_id, data.to_vet_id, operator_id=data.operator_id, reason=data.reason)
    if not alert:
        raise HTTPException(status_code=404, detail="预警工单不存在或转派失败")
    return alert


@router_alert.put("/{alert_id}/resolve", response_model=HealthAlertOut, summary="处理完成预警工单")
async def resolve_alert_endpoint(
    alert_id: int,
    data: AlertResolveRequest,
    resolver_id: Optional[int] = Query(None),
    db: Session = Depends(get_db),
):
    alert = await resolve_alert(db, alert_id, resolver_id=resolver_id, resolution_notes=data.resolution_notes)
    if not alert:
        raise HTTPException(status_code=404, detail="预警工单不存在")
    return alert


@router_alert.post("/check-escalation", summary="检查超时预警并自动升级")
async def check_escalation(db: Session = Depends(get_db)):
    result = await escalate_overdue_alerts(db)
    return {
        "escalated_count": result["escalated_count"],
        "details": [
            {
                "id": a.id,
                "livestock_id": a.livestock_id,
                "urgency": a.urgency.value,
                "status": a.status.value,
                "escalated_to_id": a.escalated_to_id,
            }
            for a in result["details"]
        ],
    }

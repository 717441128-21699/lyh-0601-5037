from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from app.database import get_db
from app.models import HealthRecord, HealthAlert, Livestock, VaccinationRecord
from app.schemas import (
    HealthRecordCreate, HealthRecordOut, HealthRecordDetailOut,
    HealthAlertOut, AlertResolveRequest, AlertEscalateCheckResult,
)
from app.services.health_alert import (
    create_health_alert, get_previous_health_records,
    get_vaccination_history, escalate_overdue_alerts, resolve_alert,
)
from app.utils.enums import AlertStatus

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


@router_alert.get("/", response_model=List[HealthAlertOut], summary="查询预警工单列表")
def list_alerts(
    status: Optional[str] = None,
    urgency: Optional[str] = None,
    db: Session = Depends(get_db),
):
    query = db.query(HealthAlert)
    if status:
        query = query.filter(HealthAlert.status == status)
    if urgency:
        query = query.filter(HealthAlert.urgency == urgency)
    return query.order_by(HealthAlert.created_at.desc()).all()


@router_alert.get("/{alert_id}", response_model=HealthAlertOut, summary="查询预警工单详情")
def get_alert(alert_id: int, db: Session = Depends(get_db)):
    alert = db.query(HealthAlert).filter(HealthAlert.id == alert_id).first()
    if not alert:
        raise HTTPException(status_code=404, detail="预警工单不存在")
    return alert


@router_alert.put("/{alert_id}/resolve", response_model=HealthAlertOut, summary="处理预警工单")
async def resolve_alert_endpoint(alert_id: int, data: AlertResolveRequest, db: Session = Depends(get_db)):
    alert = await resolve_alert(db, alert_id)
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

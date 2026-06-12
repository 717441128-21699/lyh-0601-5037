from datetime import datetime, timedelta
from typing import List, Optional
from sqlalchemy.orm import Session
from app.models import (
    HealthRecord, HealthAlert, Livestock, User, VaccinationRecord,
)
from app.utils.enums import (
    HealthCheckResult, AlertUrgency, AlertStatus, UserRole, NotificationType,
)
from app.services.notifier import push_notification, push_to_role


ABNORMAL_THRESHOLDS = {
    "cattle": {"temperature": (38.0, 39.5), "heart_rate": (48, 84), "respiratory_rate": (10, 30)},
    "sheep": {"temperature": (38.5, 40.0), "heart_rate": (60, 120), "respiratory_rate": (12, 30)},
    "pig": {"temperature": (38.0, 39.5), "heart_rate": (60, 90), "respiratory_rate": (8, 20)},
    "chicken": {"temperature": (40.5, 42.0), "heart_rate": (250, 350), "respiratory_rate": (15, 30)},
}


def determine_urgency(livestock: Livestock, record: HealthRecord) -> AlertUrgency:
    if record.result == HealthCheckResult.CRITICAL:
        return AlertUrgency.CRITICAL

    breed_key = livestock.breed.value
    thresholds = ABNORMAL_THRESHOLDS.get(breed_key, {})

    abnormal_count = 0
    if record.temperature is not None:
        temp_range = thresholds.get("temperature")
        if temp_range and (record.temperature < temp_range[0] or record.temperature > temp_range[1]):
            abnormal_count += 1
    if record.heart_rate is not None:
        hr_range = thresholds.get("heart_rate")
        if hr_range and (record.heart_rate < hr_range[0] or record.heart_rate > hr_range[1]):
            abnormal_count += 1
    if record.respiratory_rate is not None:
        rr_range = thresholds.get("respiratory_rate")
        if rr_range and (record.respiratory_rate < rr_range[0] or record.respiratory_rate > rr_range[1]):
            abnormal_count += 1

    if record.result == HealthCheckResult.ABNORMAL:
        if abnormal_count >= 2:
            return AlertUrgency.HIGH
        elif abnormal_count == 1:
            return AlertUrgency.MEDIUM
        return AlertUrgency.LOW

    return AlertUrgency.LOW


def assign_vet(db: Session, livestock: Livestock, urgency: AlertUrgency) -> Optional[User]:
    vets = db.query(User).filter(User.role == UserRole.VET).all()
    if not vets:
        return None

    breed_specialists = [v for v in vets if v.specialties and livestock.breed.value in (v.specialties or "")]

    if urgency in (AlertUrgency.HIGH, AlertUrgency.CRITICAL) and breed_specialists:
        return breed_specialists[0]

    if breed_specialists:
        return breed_specialists[0]

    return vets[0] if vets else None


def get_previous_health_records(db: Session, livestock_id: int, limit: int = 5) -> List[HealthRecord]:
    return (
        db.query(HealthRecord)
        .filter(HealthRecord.livestock_id == livestock_id)
        .order_by(HealthRecord.check_date.desc())
        .limit(limit)
        .all()
    )


def get_vaccination_history(db: Session, livestock_id: int) -> List[VaccinationRecord]:
    return (
        db.query(VaccinationRecord)
        .filter(VaccinationRecord.livestock_id == livestock_id)
        .order_by(VaccinationRecord.vaccination_date.desc())
        .all()
    )


async def create_health_alert(
    db: Session, record: HealthRecord, livestock: Livestock
) -> Optional[HealthAlert]:
    if record.result == HealthCheckResult.NORMAL:
        return None

    urgency = determine_urgency(livestock, record)
    vet = assign_vet(db, livestock, urgency)

    timeout_map = {
        AlertUrgency.CRITICAL: 4,
        AlertUrgency.HIGH: 12,
        AlertUrgency.MEDIUM: 24,
        AlertUrgency.LOW: 48,
    }

    alert = HealthAlert(
        health_record_id=record.id,
        livestock_id=livestock.id,
        urgency=urgency,
        status=AlertStatus.ASSIGNED if vet else AlertStatus.PENDING,
        alert_type=f"健康异常-{record.result.value}",
        description=f"牲畜耳标{livestock.ear_tag}健康检查异常：{record.symptoms or record.diagnosis or '异常指标'}",
        assigned_vet_id=vet.id if vet else None,
        timeout_hours=timeout_map.get(urgency, 24),
    )
    db.add(alert)
    db.commit()
    db.refresh(alert)

    if vet:
        await push_notification(
            db, vet.id, NotificationType.HEALTH_ALERT,
            f"健康预警 - {urgency.value}级别",
            alert.description,
            alert.id,
        )

    await push_to_role(
        db, UserRole.FARM_MANAGER, NotificationType.HEALTH_ALERT,
        f"健康预警通知 - {livestock.ear_tag}",
        alert.description,
        alert.id,
    )

    return alert


async def escalate_overdue_alerts(db: Session) -> dict:
    now = datetime.utcnow()
    overdue_alerts = (
        db.query(HealthAlert)
        .filter(
            HealthAlert.status.in_([AlertStatus.ASSIGNED, AlertStatus.PENDING]),
            HealthAlert.urgency.in_([AlertUrgency.LOW, AlertUrgency.MEDIUM, AlertUrgency.HIGH, AlertUrgency.CRITICAL]),
        )
        .all()
    )

    escalated = []
    for alert in overdue_alerts:
        deadline = alert.created_at + timedelta(hours=alert.timeout_hours)
        if now > deadline and alert.status != AlertStatus.ESCALATED:
            farm_managers = db.query(User).filter(User.role == UserRole.FARM_MANAGER).all()
            manager = farm_managers[0] if farm_managers else None

            alert.status = AlertStatus.ESCALATED
            alert.escalated_to_id = manager.id if manager else None
            alert.escalated_at = now

            if manager:
                await push_notification(
                    db, manager.id, NotificationType.ALERT_ESCALATION,
                    f"预警超时升级 - 耳标{alert.livestock_id}",
                    f"健康预警工单#{alert.id}已超时{alert.timeout_hours}小时未处理，已升级至场长",
                    alert.id,
                )

            escalated.append(alert)

    if escalated:
        db.commit()

    return {"escalated_count": len(escalated), "details": escalated}


def resolve_alert(db: Session, alert_id: int) -> Optional[HealthAlert]:
    alert = db.query(HealthAlert).filter(HealthAlert.id == alert_id).first()
    if not alert:
        return None
    alert.status = AlertStatus.RESOLVED
    alert.resolved_at = datetime.utcnow()
    db.commit()
    db.refresh(alert)
    return alert

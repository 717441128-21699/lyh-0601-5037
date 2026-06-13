from datetime import datetime, timedelta
from typing import List, Optional
from sqlalchemy.orm import Session
from app.models import (
    HealthRecord, HealthAlert, Livestock, User, VaccinationRecord,
    AlertTimeline,
)
from app.utils.enums import (
    HealthCheckResult, AlertUrgency, AlertStatus, UserRole, NotificationType,
    AlertTimelineAction,
)
from app.services.notifier import push_notification, push_to_role, push_to_multiple_roles, push_alert_status_update


ABNORMAL_THRESHOLDS = {
    "cattle": {"temperature": (38.0, 39.5), "heart_rate": (48, 84), "respiratory_rate": (10, 30)},
    "sheep": {"temperature": (38.5, 40.0), "heart_rate": (60, 120), "respiratory_rate": (12, 30)},
    "pig": {"temperature": (38.0, 39.5), "heart_rate": (60, 90), "respiratory_rate": (8, 20)},
    "chicken": {"temperature": (40.5, 42.0), "heart_rate": (250, 350), "respiratory_rate": (15, 30)},
}


def add_timeline(
    db: Session,
    alert_id: int,
    action: AlertTimelineAction,
    operator_id: Optional[int] = None,
    from_vet_id: Optional[int] = None,
    to_vet_id: Optional[int] = None,
    details: Optional[str] = None,
) -> AlertTimeline:
    tl = AlertTimeline(
        alert_id=alert_id,
        action=action,
        operator_id=operator_id,
        from_vet_id=from_vet_id,
        to_vet_id=to_vet_id,
        details=details,
    )
    db.add(tl)
    db.flush()
    return tl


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
    db.flush()

    add_timeline(
        db, alert.id, AlertTimelineAction.CREATED,
        operator_id=record.vet_id,
        details=f"创建预警：{urgency.value}",
    )
    if vet:
        add_timeline(
            db, alert.id, AlertTimelineAction.ASSIGNED,
            operator_id=record.vet_id,
            to_vet_id=vet.id,
            details=f"分配给兽医：{vet.name}",
        )

    db.commit()
    db.refresh(alert)

    vet_text = f"已分配给兽医{vet.name}" if vet else "待分配兽医"
    full_content = (
        f"{alert.description}\n"
        f"紧急度：{urgency.value} | {vet_text} | 超时时间：{alert.timeout_hours}小时\n"
        f"体温：{record.temperature}℃ | 心率：{record.heart_rate}次/分 | 呼吸：{record.respiratory_rate}次/分"
    )

    if vet:
        await push_notification(
            db, vet.id, NotificationType.HEALTH_ALERT,
            f"【{urgency.value.upper()}】健康预警 - {livestock.ear_tag}",
            full_content,
            alert.id,
        )

    await push_to_multiple_roles(
        db,
        [UserRole.FARM_MANAGER, UserRole.BREEDER],
        NotificationType.HEALTH_ALERT,
        f"【{urgency.value.upper()}】健康预警通知 - {livestock.ear_tag}",
        full_content,
        alert.id,
    )

    await push_alert_status_update(db, alert.id, AlertStatus.ASSIGNED.value)

    return alert


async def create_manual_health_alert(db: Session, data) -> Optional[HealthAlert]:
    from app.schemas import HealthAlertCreate
    from app.utils.enums import AlertStatus, AlertTimelineAction

    livestock = db.query(Livestock).filter(Livestock.id == data.livestock_id).first()
    if not livestock:
        return None

    vet = None
    if data.assigned_vet_id:
        vet = db.query(User).filter(User.id == data.assigned_vet_id).first()

    status = AlertStatus.ASSIGNED if vet else AlertStatus.PENDING
    alert_type = data.alert_type or "手动上报异常"
    description = data.description or f"牲畜{livestock.ear_tag}健康异常"

    alert = HealthAlert(
        health_record_id=data.health_record_id,
        livestock_id=data.livestock_id,
        urgency=data.urgency,
        status=status,
        alert_type=alert_type,
        description=description,
        assigned_vet_id=vet.id if vet else None,
        timeout_hours=data.timeout_hours,
    )
    db.add(alert)
    db.flush()

    add_timeline(
        db, alert.id, AlertTimelineAction.CREATED,
        details=f"手动创建预警：{data.urgency.value} | {description}",
    )
    if vet:
        add_timeline(
            db, alert.id, AlertTimelineAction.ASSIGNED,
            to_vet_id=vet.id,
            details=f"分配给兽医：{vet.name}",
        )

    db.commit()
    db.refresh(alert)

    full_content = (
        f"{description}\n"
        f"紧急度：{data.urgency.value} | 状态：{status.value} | 超时：{data.timeout_hours}小时\n"
    )
    if data.symptoms:
        full_content += f"症状：{data.symptoms}\n"
    if vet:
        full_content += f"已分配给兽医：{vet.name}"
    else:
        full_content += "待分配兽医"

    if vet:
        await push_notification(
            db, vet.id, NotificationType.HEALTH_ALERT,
            f"【{data.urgency.value.upper()}】健康预警 - {livestock.ear_tag}",
            full_content, alert.id,
        )

    await push_to_multiple_roles(
        db, [UserRole.FARM_MANAGER, UserRole.BREEDER],
        NotificationType.HEALTH_ALERT,
        f"【{data.urgency.value.upper()}】健康预警通知 - {livestock.ear_tag}",
        full_content, alert.id,
    )

    await push_alert_status_update(db, alert.id, status.value)
    return alert


def get_alert_detail(db: Session, alert_id: int) -> Optional[HealthAlert]:
        return db.query(HealthAlert).filter(HealthAlert.id == alert_id).first()


async def accept_alert(db: Session, alert_id: int, vet_id: int) -> Optional[HealthAlert]:
    alert = db.query(HealthAlert).filter(HealthAlert.id == alert_id).first()
    if not alert:
        return None
    if alert.status in (AlertStatus.RESOLVED, AlertStatus.ESCALATED):
        return alert

    if alert.assigned_vet_id != vet_id:
        return None

    alert.status = AlertStatus.IN_PROGRESS
    add_timeline(
        db, alert.id, AlertTimelineAction.ACCEPTED,
        operator_id=vet_id,
        details=f"兽医接单处理",
    )
    db.commit()
    db.refresh(alert)

    await push_alert_status_update(db, alert.id, AlertStatus.IN_PROGRESS.value, {
        "action": "accepted",
        "accepted_by": vet_id,
    })
    return alert


async def start_processing_alert(db: Session, alert_id: int, vet_id: int, notes: Optional[str] = None) -> Optional[HealthAlert]:
    alert = db.query(HealthAlert).filter(HealthAlert.id == alert_id).first()
    if not alert:
        return None
    if alert.status == AlertStatus.RESOLVED:
        return alert

    alert.status = AlertStatus.IN_PROGRESS
    add_timeline(
        db, alert.id, AlertTimelineAction.IN_PROGRESS,
        operator_id=vet_id,
        details=notes or "开始处理",
    )
    db.commit()
    db.refresh(alert)

    await push_alert_status_update(db, alert.id, AlertStatus.IN_PROGRESS.value, {
        "action": "processing",
        "notes": notes,
    })
    return alert


async def transfer_alert(db: Session, alert_id: int, from_vet_id: int, to_vet_id: int, operator_id: Optional[int] = None, reason: Optional[str] = None) -> Optional[HealthAlert]:
    alert = db.query(HealthAlert).filter(HealthAlert.id == alert_id).first()
    if not alert:
        return None
    if alert.status == AlertStatus.RESOLVED:
        return alert

    to_vet = db.query(User).filter(User.id == to_vet_id).first()
    if not to_vet or to_vet.role != UserRole.VET:
        return None

    old_vet_id = alert.assigned_vet_id
    alert.assigned_vet_id = to_vet_id
    alert.status = AlertStatus.TRANSFERRED

    add_timeline(
        db, alert.id, AlertTimelineAction.TRANSFERRED,
        operator_id=operator_id or from_vet_id,
        from_vet_id=old_vet_id,
        to_vet_id=to_vet_id,
        details=reason or f"转派到兽医{to_vet.name}",
    )
    db.commit()
    db.refresh(alert)

    livestock = db.query(Livestock).filter(Livestock.id == alert.livestock_id).first()
    ear_tag = livestock.ear_tag if livestock else str(alert.livestock_id)

    transfer_content = (
        f"预警工单#{alert_id}已转派\n"
        f"牲畜：{ear_tag} | 紧急度：{alert.urgency.value}\n"
        f"由兽医ID#{from_vet_id} 转派至 兽医{to_vet.name}\n"
        f"原因：{reason or '工作安排调整'}"
    )

    await push_notification(
        db, to_vet_id, NotificationType.HEALTH_ALERT,
        f"【预警转派】{ear_tag} - 您收到转派工单",
        transfer_content,
        alert.id,
    )
    await push_alert_status_update(db, alert.id, AlertStatus.TRANSFERRED.value, {
        "action": "transferred",
        "from_vet": from_vet_id,
        "to_vet": to_vet_id,
    })
    return alert


async def escalate_overdue_alerts(db: Session) -> dict:
    now = datetime.utcnow()
    overdue_alerts = (
        db.query(HealthAlert)
        .filter(
            HealthAlert.status.in_([
                AlertStatus.ASSIGNED, AlertStatus.PENDING, AlertStatus.IN_PROGRESS, AlertStatus.TRANSFERRED]),
            HealthAlert.urgency.in_([AlertUrgency.LOW, AlertUrgency.MEDIUM, AlertUrgency.HIGH, AlertUrgency.CRITICAL]),
        )
        .all()
    )

    escalated = []
    for alert in overdue_alerts:
        deadline = alert.created_at + timedelta(hours=alert.timeout_hours)
        if now > deadline and alert.status not in (AlertStatus.ESCALATED, AlertStatus.RESOLVED):
            farm_managers = db.query(User).filter(User.role == UserRole.FARM_MANAGER).all()
            manager = farm_managers[0] if farm_managers else None

            alert.status = AlertStatus.ESCALATED
            alert.escalated_to_id = manager.id if manager else None
            alert.escalated_at = now

            add_timeline(
                db, alert.id, AlertTimelineAction.ESCALATED,
                operator_id=manager.id if manager else None,
                to_vet_id=manager.id if manager else None,
                details=f"超时{alert.timeout_hours}小时未处理，升级至场长",
            )

            livestock = db.query(Livestock).filter(Livestock.id == alert.livestock_id).first()
            ear_tag = livestock.ear_tag if livestock else str(alert.livestock_id)

            escalation_content = (
                f"健康预警工单#{alert.id}已超时{alert.timeout_hours}小时未处理，已升级至场长\n"
                f"牲畜：{ear_tag} | 紧急度：{alert.urgency.value}\n"
                f"原分配兽医ID：{alert.assigned_vet_id}\n"
                f"预警描述：{alert.description}"
            )

            if manager:
                await push_notification(
                    db, manager.id, NotificationType.ALERT_ESCALATION,
                    f"【预警升级】超时未处理 - {ear_tag}",
                    escalation_content,
                    alert.id,
                )

            if alert.assigned_vet_id:
                await push_notification(
                    db, alert.assigned_vet_id, NotificationType.ALERT_ESCALATION,
                    f"【预警升级】您负责的工单已超时 - {ear_tag}",
                    escalation_content,
                    alert.id,
                )

            await push_to_role(
                db, UserRole.BREEDER, NotificationType.ALERT_ESCALATION,
                f"【预警升级】{ear_tag} - 工单已升级到场长",
                escalation_content,
                alert.id,
            )

            await push_alert_status_update(db, alert.id, AlertStatus.ESCALATED.value, {
                "escalated_to": manager.id if manager else None,
                "escalation_reason": f"超时{alert.timeout_hours}小时未处理",
            })

            escalated.append(alert)

    if escalated:
        db.commit()

    return {"escalated_count": len(escalated), "details": escalated}


async def resolve_alert(db: Session, alert_id: int, resolver_id: Optional[int] = None, resolution_notes: Optional[str] = None) -> Optional[HealthAlert]:
    alert = db.query(HealthAlert).filter(HealthAlert.id == alert_id).first()
    if not alert:
        return None
    old_status = alert.status
    alert.status = AlertStatus.RESOLVED
    alert.resolved_at = datetime.utcnow()

    add_timeline(
        db, alert.id, AlertTimelineAction.RESOLVED,
        operator_id=resolver_id,
        details=resolution_notes or "处理完成",
    )
    db.commit()
    db.refresh(alert)

    livestock = db.query(Livestock).filter(Livestock.id == alert.livestock_id).first()
    ear_tag = livestock.ear_tag if livestock else str(alert.livestock_id)

    resolve_content = (
        f"健康预警工单#{alert_id}已处理完成\n"
        f"牲畜：{ear_tag} | 紧急度：{alert.urgency.value}\n"
        f"处理人ID：{resolver_id}\n"
        f"处理时间：{alert.resolved_at.strftime('%Y-%m-%d %H:%M:%S')}\n"
        f"处理备注：{resolution_notes or '无'}"
    )

    if alert.assigned_vet_id:
        await push_notification(
            db, alert.assigned_vet_id, NotificationType.HEALTH_ALERT,
            f"【预警处理完成】{ear_tag}",
            resolve_content,
            alert.id,
        )
    if alert.escalated_to_id:
        await push_notification(
            db, alert.escalated_to_id, NotificationType.HEALTH_ALERT,
            f"【预警处理完成】{ear_tag}",
            resolve_content,
            alert.id,
        )

    await push_to_multiple_roles(
        db,
        [UserRole.FARM_MANAGER, UserRole.BREEDER],
        NotificationType.HEALTH_ALERT,
        f"【预警处理完成】{ear_tag}",
        resolve_content,
        alert.id,
    )

    await push_alert_status_update(db, alert.id, AlertStatus.RESOLVED.value, {
        "resolver_id": resolver_id,
        "resolution_notes": resolution_notes,
    })

    return alert


def list_alerts(db: Session,
    status: Optional[AlertStatus] = None,
    vet_id: Optional[int] = None,
    urgency: Optional[AlertUrgency] = None,
    limit: int = 100,
) -> List[HealthAlert]:
    query = db.query(HealthAlert)
    if status:
        query = query.filter(HealthAlert.status == status)
    if vet_id:
        query = query.filter(HealthAlert.assigned_vet_id == vet_id)
    if urgency:
        query = query.filter(HealthAlert.urgency == urgency)
    return query.order_by(HealthAlert.created_at.desc()).limit(limit).all()

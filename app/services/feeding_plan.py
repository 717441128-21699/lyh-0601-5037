from datetime import datetime, timedelta
from typing import List, Optional, Tuple
import json
from sqlalchemy.orm import Session
from sqlalchemy import and_
from app.models import (
    Livestock, FeedInventory, FeedingPlan, FeedingInstruction,
    FeedingPlanChange, FeedInventoryLog, User,
)
from app.utils.enums import (
    FeedType, FeedingInstructionStatus, UserRole, NotificationType,
    FeedingPlanStatus, FeedingPlanChangeType, InventoryOperationType,
    LivestockBreed,
)
from app.schemas import FeedingPlanCreate, FeedingPlanUpdate
from app.services.notifier import (
    push_notification, push_to_role, push_to_multiple_roles,
    push_feeding_plan_update_to_ws,
)


async def create_feeding_plan(
    db: Session, data: FeedingPlanCreate
) -> FeedingPlan:
    plan = FeedingPlan(
        name=data.name,
        version=1,
        status=FeedingPlanStatus.ACTIVE,
        breed=data.breed,
        age_days_min=data.age_days_min,
        age_days_max=data.age_days_max,
        weight_min=data.weight_min,
        weight_max=data.weight_max,
        daily_roughage_kg=data.daily_roughage_kg,
        daily_concentrate_kg=data.daily_concentrate_kg,
        daily_mineral_kg=data.daily_mineral_kg,
        daily_premix_kg=data.daily_premix_kg,
        notes=data.notes,
        created_by=data.created_by,
    )
    db.add(plan)
    db.flush()

    new_values = json.dumps({
        "name": data.name,
        "breed": data.breed.value if isinstance(data.breed, LivestockBreed) else data.breed,
        "age_days_min": data.age_days_min,
        "age_days_max": data.age_days_max,
        "weight_min": data.weight_min,
        "weight_max": data.weight_max,
        "daily_roughage_kg": data.daily_roughage_kg,
        "daily_concentrate_kg": data.daily_concentrate_kg,
        "daily_mineral_kg": data.daily_mineral_kg,
        "daily_premix_kg": data.daily_premix_kg,
    }, ensure_ascii=False)

    change = FeedingPlanChange(
        plan_id=plan.id,
        change_type=FeedingPlanChangeType.CREATED,
        old_values=None,
        new_values=new_values,
        description=f"新建饲养方案#{plan.id} - {plan.name or data.breed.value}",
        operator_id=data.created_by,
    )
    db.add(change)
    db.commit()
    db.refresh(plan)

    breed_label = data.breed.value if isinstance(data.breed, LivestockBreed) else data.breed
    title = f"饲养方案新增 - 方案#{plan.id} {plan.name or breed_label}"
    content = (
        f"方案#{plan.id} 已创建，版本 v1\n"
        f"适用品种：{breed_label}\n"
        f"日龄范围：{plan.age_days_min}~{plan.age_days_max}天\n"
        f"体重范围：{plan.weight_min}~{plan.weight_max}kg\n"
        f"日用量：粗饲料{plan.daily_roughage_kg}kg | 精饲料{plan.daily_concentrate_kg}kg | "
        f"矿物质{plan.daily_mineral_kg}kg | 预混料{plan.daily_premix_kg}kg"
    )
    await push_to_multiple_roles(
        db,
        [UserRole.FARM_MANAGER, UserRole.BREEDER, UserRole.VET],
        NotificationType.FEEDING_PLAN_CHANGE,
        title,
        content,
        plan.id,
    )
    try:
        await push_feeding_plan_update_to_ws(
            plan.id, "created", plan.version,
            breed=breed_label,
            daily_roughage_kg=plan.daily_roughage_kg,
            daily_concentrate_kg=plan.daily_concentrate_kg,
            daily_mineral_kg=plan.daily_mineral_kg,
            daily_premix_kg=plan.daily_premix_kg,
        )
    except Exception:
        pass

    return plan


async def update_feeding_plan(
    db: Session, plan_id: int, data: FeedingPlanUpdate
) -> Optional[FeedingPlan]:
    plan = db.query(FeedingPlan).filter(FeedingPlan.id == plan_id).first()
    if not plan:
        return None
    if plan.status == FeedingPlanStatus.DISABLED:
        return None

    old_values_dict = {
        "name": plan.name,
        "age_days_min": plan.age_days_min,
        "age_days_max": plan.age_days_max,
        "weight_min": plan.weight_min,
        "weight_max": plan.weight_max,
        "daily_roughage_kg": plan.daily_roughage_kg,
        "daily_concentrate_kg": plan.daily_concentrate_kg,
        "daily_mineral_kg": plan.daily_mineral_kg,
        "daily_premix_kg": plan.daily_premix_kg,
    }

    changed_fields = {}
    for field, new_val in data.model_dump(exclude_unset=True).items():
        if field == "operator_id":
            continue
        if hasattr(plan, field) and getattr(plan, field) != new_val:
            changed_fields[field] = {
                "old": getattr(plan, field),
                "new": new_val,
            }
            setattr(plan, field, new_val)

    if not changed_fields:
        db.refresh(plan)
        return plan

    plan.version += 1
    plan.status = FeedingPlanStatus.MODIFIED
    db.flush()

    old_values = json.dumps(old_values_dict, ensure_ascii=False)
    new_values = json.dumps({
        "name": plan.name,
        "age_days_min": plan.age_days_min,
        "age_days_max": plan.age_days_max,
        "weight_min": plan.weight_min,
        "weight_max": plan.weight_max,
        "daily_roughage_kg": plan.daily_roughage_kg,
        "daily_concentrate_kg": plan.daily_concentrate_kg,
        "daily_mineral_kg": plan.daily_mineral_kg,
        "daily_premix_kg": plan.daily_premix_kg,
    }, ensure_ascii=False)

    change_desc_parts = []
    feed_keys = ["daily_roughage_kg", "daily_concentrate_kg", "daily_mineral_kg", "daily_premix_kg"]
    feed_names = {
        "daily_roughage_kg": "粗饲料(kg)",
        "daily_concentrate_kg": "精饲料(kg)",
        "daily_mineral_kg": "矿物质(kg)",
        "daily_premix_kg": "预混料(kg)",
    }
    for k, v in changed_fields.items():
        if k in feed_keys:
            change_desc_parts.append(f"{feed_names[k]}: {v['old']} -> {v['new']}")
        elif k == "age_days_min" or k == "age_days_max":
            change_desc_parts.append(f"{k}: {v['old']}天 -> {v['new']}天")
        elif k == "weight_min" or k == "weight_max":
            change_desc_parts.append(f"{k}: {v['old']}kg -> {v['new']}kg")
        else:
            change_desc_parts.append(f"{k}: {v['old']} -> {v['new']}")
    description = "方案调整:" + "; ".join(change_desc_parts)

    change = FeedingPlanChange(
        plan_id=plan.id,
        change_type=FeedingPlanChangeType.MODIFIED,
        old_values=old_values,
        new_values=new_values,
        description=description,
        operator_id=data.operator_id,
    )
    db.add(change)
    db.commit()
    db.refresh(plan)

    title = f"饲养方案调整 - 方案#{plan.id} {plan.name or plan.breed.value}"
    content = (
        f"方案#{plan.id} 已更新至版本 v{plan.version}\n"
        f"适用品种：{plan.breed.value}\n"
        f"日龄范围：{plan.age_days_min}~{plan.age_days_max}天\n"
        f"体重范围：{plan.weight_min}~{plan.weight_max}kg\n"
        f"调整内容：\n" + "\n".join(change_desc_parts)
    )
    await push_to_multiple_roles(
        db,
        [UserRole.FARM_MANAGER, UserRole.BREEDER, UserRole.VET],
        NotificationType.FEEDING_PLAN_CHANGE,
        title,
        content,
        plan.id,
    )
    try:
        await push_feeding_plan_update_to_ws(
            plan.id, "modified", plan.version,
            breed=plan.breed.value,
            changes=changed_fields,
            change_desc=description,
        )
    except Exception:
        pass

    return plan


async def disable_feeding_plan(
    db: Session, plan_id: int, operator_id: Optional[int] = None, reason: Optional[str] = None
) -> Optional[FeedingPlan]:
    plan = db.query(FeedingPlan).filter(FeedingPlan.id == plan_id).first()
    if not plan:
        return None
    if plan.status == FeedingPlanStatus.DISABLED:
        return plan

    old_status = plan.status.value
    old_breed = plan.breed.value if isinstance(plan.breed, LivestockBreed) else plan.breed
    old_daily = {
        "daily_roughage_kg": plan.daily_roughage_kg,
        "daily_concentrate_kg": plan.daily_concentrate_kg,
        "daily_mineral_kg": plan.daily_mineral_kg,
        "daily_premix_kg": plan.daily_premix_kg,
    }

    plan.status = FeedingPlanStatus.DISABLED
    db.flush()

    description = f"停用方案#{plan.id}" + (f"，原因：{reason}" if reason else "")
    old_values = json.dumps({
        "status": old_status,
        "version": plan.version,
        "breed": old_breed,
        **old_daily,
    }, ensure_ascii=False)
    new_values = json.dumps({
        "status": FeedingPlanStatus.DISABLED.value,
    }, ensure_ascii=False)
    change = FeedingPlanChange(
        plan_id=plan.id,
        change_type=FeedingPlanChangeType.DISABLED,
        old_values=old_values,
        new_values=new_values,
        description=description,
        operator_id=operator_id,
    )
    db.add(change)
    db.commit()
    db.refresh(plan)

    title = f"饲养方案停用 - 方案#{plan.id} {plan.name or old_breed}"
    content = (
        f"方案#{plan.id} 已被停用\n"
        f"版本：v{plan.version}\n"
        f"适用品种：{old_breed}\n"
        f"停用前状态：{old_status}\n"
        f"停用前日用量：粗饲料{old_daily['daily_roughage_kg']}kg | 精饲料{old_daily['daily_concentrate_kg']}kg | "
        f"矿物质{old_daily['daily_mineral_kg']}kg | 预混料{old_daily['daily_premix_kg']}kg\n"
        f"停用原因：{reason or '无'}\n"
        f"请及时为相关牲畜调整饲养方案"
    )
    await push_to_multiple_roles(
        db,
        [UserRole.FARM_MANAGER, UserRole.BREEDER, UserRole.VET],
        NotificationType.FEEDING_PLAN_CHANGE,
        title,
        content,
        plan.id,
    )
    try:
        await push_feeding_plan_update_to_ws(
            plan.id, "disabled", plan.version,
            breed=old_breed,
            old_status=old_status,
            reason=reason,
            daily_roughage_kg=old_daily["daily_roughage_kg"],
            daily_concentrate_kg=old_daily["daily_concentrate_kg"],
            daily_mineral_kg=old_daily["daily_mineral_kg"],
            daily_premix_kg=old_daily["daily_premix_kg"],
        )
    except Exception:
        pass

    return plan


def list_feeding_plans(
    db: Session,
    breed: Optional[LivestockBreed] = None,
    status: Optional[FeedingPlanStatus] = None,
) -> List[FeedingPlan]:
    query = db.query(FeedingPlan)
    if breed:
        query = query.filter(FeedingPlan.breed == breed)
    if status:
        query = query.filter(FeedingPlan.status == status)
    return query.order_by(FeedingPlan.id.desc()).all()


def get_feeding_plan_detail(db: Session, plan_id: int) -> Optional[FeedingPlan]:
    return db.query(FeedingPlan).filter(FeedingPlan.id == plan_id).first()


def calculate_optimal_plan(
    db: Session, livestock: Livestock
) -> Optional[FeedingPlan]:
    age_days = (datetime.utcnow() - livestock.birth_date).days

    plan = (
        db.query(FeedingPlan)
        .filter(
            FeedingPlan.breed == livestock.breed,
            FeedingPlan.status != FeedingPlanStatus.DISABLED,
            FeedingPlan.age_days_min <= age_days,
            FeedingPlan.age_days_max >= age_days,
            FeedingPlan.weight_min <= livestock.weight,
            FeedingPlan.weight_max >= livestock.weight,
        )
        .order_by(FeedingPlan.version.desc(), FeedingPlan.id.desc())
        .first()
    )
    return plan


def check_feed_availability(
    db: Session, feed_type: FeedType, required_kg: float
) -> Tuple[bool, Optional[FeedInventory]]:
    feed = db.query(FeedInventory).filter(FeedInventory.feed_type == feed_type).first()
    if not feed:
        return False, None
    if feed.stock_kg < required_kg:
        return False, feed
    return True, feed


def write_feed_log(
    db: Session,
    feed: FeedInventory,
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
        feed_id=feed.id,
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
    return log


async def generate_feeding_instructions(
    db: Session, livestock_id: int
) -> dict:
    livestock = db.query(Livestock).filter(Livestock.id == livestock_id).first()
    if not livestock:
        return {"success": False, "error": "牲畜不存在"}

    plan = calculate_optimal_plan(db, livestock)
    if not plan:
        return {"success": False, "error": f"未找到品种={livestock.breed.value}、日龄范围、体重范围匹配的饲养方案"}

    feed_requirements = [
        (FeedType.ROUGHAGE, plan.daily_roughage_kg),
        (FeedType.CONCENTRATE, plan.daily_concentrate_kg),
        (FeedType.MINERAL, plan.daily_mineral_kg),
        (FeedType.PREMIX, plan.daily_premix_kg),
    ]

    insufficient = []
    available_feeds = {}

    for feed_type, required_kg in feed_requirements:
        if required_kg <= 0:
            continue
        ok, feed = check_feed_availability(db, feed_type, required_kg)
        if ok and feed:
            available_feeds[feed_type] = feed
        else:
            if feed:
                insufficient.append(
                    f"饲料[{feed.name}]库存不足：需要{required_kg}kg，当前库存{feed.stock_kg:.1f}kg"
                )
            else:
                insufficient.append(
                    f"饲料类型[{feed_type.value}]无库存记录"
                )

    if insufficient:
        insufficient_detail = "；".join(insufficient)
        await push_to_multiple_roles(
            db,
            [UserRole.FARM_MANAGER, UserRole.PROCUREMENT, UserRole.BREEDER],
            NotificationType.FEEDING_PLAN_CHANGE,
            "饲料库存不足，喂食指令生成失败",
            f"耳标{livestock.ear_tag}的喂食指令生成失败，请尽快补充饲料：\n{insufficient_detail}",
            livestock_id,
        )
        return {
            "success": False,
            "error": "饲料库存不足，喂食指令已拒绝",
            "details": insufficient,
        }

    now = datetime.utcnow()
    scheduled_times = [
        now.replace(hour=6, minute=0, second=0, microsecond=0) + timedelta(days=1),
        now.replace(hour=12, minute=0, second=0, microsecond=0) + timedelta(days=1),
        now.replace(hour=18, minute=0, second=0, microsecond=0) + timedelta(days=1),
    ]

    instructions = []
    for feed_type, required_kg in feed_requirements:
        if required_kg <= 0:
            continue
        feed = available_feeds.get(feed_type)
        if not feed:
            continue
        before_stock = feed.stock_kg
        feed.stock_kg -= required_kg
        after_stock = feed.stock_kg

        write_feed_log(
            db, feed,
            InventoryOperationType.CONSUME,
            required_kg, before_stock, after_stock,
            reference_type="feeding_plan",
            reference_id=plan.id,
            remark=f"方案#{plan.id}v{plan.version} 耳标{livestock.ear_tag}日用量",
        )

        for sched_time in scheduled_times:
            per_meal = round(required_kg / 3, 2)
            instruction = FeedingInstruction(
                livestock_id=livestock.id,
                feed_id=feed.id,
                quantity_kg=per_meal,
                scheduled_time=sched_time,
                status=FeedingInstructionStatus.PENDING,
                plan_id=plan.id,
                plan_version=plan.version,
            )
            db.add(instruction)
            instructions.append(instruction)

    db.commit()

    feed_detail_lines = []
    for feed_type, qty in feed_requirements:
        if qty > 0:
            feed_detail_lines.append(f"{feed_type.value}: {qty}kg/日")
    feed_detail = "\n".join(feed_detail_lines)

    success_content = (
        f"耳标{livestock.ear_tag}的饲养方案已确认：\n"
        f"品种：{livestock.breed.value} | 日龄：{livestock.age_days}天 | 体重：{livestock.weight}kg\n"
        f"方案ID：#{plan.id} 版本：v{plan.version}\n"
        f"喂食安排：共生成{len(instructions)}条指令（明日早/中/晚各一次）\n"
        f"饲料用量：\n{feed_detail}"
    )

    await push_to_multiple_roles(
        db,
        [UserRole.FARM_MANAGER, UserRole.BREEDER, UserRole.VET],
        NotificationType.FEEDING_PLAN_CHANGE,
        f"饲养方案应用 - 耳标{livestock.ear_tag}",
        success_content,
        livestock_id,
    )

    return {
        "success": True,
        "plan_id": plan.id,
        "plan_version": plan.version,
        "livestock_id": livestock.id,
        "instructions_count": len(instructions),
        "feed_consumed": {
            ft.value: qty for ft, qty in feed_requirements if qty > 0
        },
    }


def get_livestock_feeding_plan(db: Session, livestock_id: int) -> Optional[FeedingPlan]:
    livestock = db.query(Livestock).filter(Livestock.id == livestock_id).first()
    if not livestock:
        return None
    return calculate_optimal_plan(db, livestock)


def list_feeding_instructions(
    db: Session, livestock_id: int, status: Optional[FeedingInstructionStatus] = None
) -> List[FeedingInstruction]:
    query = db.query(FeedingInstruction).filter(FeedingInstruction.livestock_id == livestock_id)
    if status:
        query = query.filter(FeedingInstruction.status == status)
    return query.order_by(FeedingInstruction.scheduled_time.desc()).all()


def execute_feeding_instruction(
    db: Session, instruction_id: int, executor_id: Optional[int] = None
) -> Optional[FeedingInstruction]:
    instruction = db.query(FeedingInstruction).filter(FeedingInstruction.id == instruction_id).first()
    if not instruction:
        return None
    instruction.status = FeedingInstructionStatus.EXECUTED
    instruction.executed_at = datetime.utcnow()
    instruction.executed_by = executor_id
    db.commit()
    db.refresh(instruction)
    return instruction


def get_feed_inventory_logs(
    db: Session, feed_id: Optional[int] = None, limit: int = 100
) -> List[FeedInventoryLog]:
    query = db.query(FeedInventoryLog)
    if feed_id:
        query = query.filter(FeedInventoryLog.feed_id == feed_id)
    return query.order_by(FeedInventoryLog.created_at.desc()).limit(limit).all()

from datetime import datetime, timedelta
from typing import List, Optional, Tuple
from sqlalchemy.orm import Session
from sqlalchemy import and_
from app.models import (
    Livestock, FeedInventory, FeedingPlan, FeedingInstruction,
)
from app.utils.enums import FeedType, FeedingInstructionStatus, UserRole, NotificationType
from app.services.notifier import push_notification, push_to_role, push_to_multiple_roles


def calculate_optimal_plan(
    db: Session, livestock: Livestock
) -> Optional[FeedingPlan]:
    age_days = (datetime.utcnow() - livestock.birth_date).days

    plan = (
        db.query(FeedingPlan)
        .filter(
            FeedingPlan.breed == livestock.breed,
            FeedingPlan.age_days_min <= age_days,
            FeedingPlan.age_days_max >= age_days,
            FeedingPlan.weight_min <= livestock.weight,
            FeedingPlan.weight_max >= livestock.weight,
        )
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
    instructions = []

    for feed_type, required_kg in feed_requirements:
        if required_kg <= 0:
            continue
        available, feed = check_feed_availability(db, feed_type, required_kg)
        if not available:
            if feed:
                insufficient.append(
                    f"饲料[{feed.name}]库存不足：需要{required_kg}kg，当前库存{feed.stock_kg:.1f}kg，请及时补充"
                )
            else:
                insufficient.append(
                    f"饲料类型[{feed_type.value}]无库存记录，请先添加库存"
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

    for feed_type, required_kg in feed_requirements:
        if required_kg <= 0:
            continue
        available, feed = check_feed_availability(db, feed_type, required_kg)
        if available and feed:
            feed.stock_kg -= required_kg

            for idx, sched_time in enumerate(scheduled_times):
                per_meal = round(required_kg / 3, 2)
                instruction = FeedingInstruction(
                    livestock_id=livestock.id,
                    feed_id=feed.id,
                    quantity_kg=per_meal,
                    scheduled_time=sched_time,
                    status=FeedingInstructionStatus.PENDING,
                    plan_id=plan.id,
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
        f"耳标{livestock.ear_tag}的饲养方案已更新：\n"
        f"品种：{livestock.breed.value} | 日龄：{livestock.age_days}天 | 体重：{livestock.weight}kg\n"
        f"方案ID：#{plan.id}\n"
        f"喂食安排：共生成{len(instructions)}条指令（明日早/中/晚各一次）\n"
        f"饲料用量：\n{feed_detail}"
    )

    await push_to_multiple_roles(
        db,
        [UserRole.FARM_MANAGER, UserRole.BREEDER, UserRole.VET],
        NotificationType.FEEDING_PLAN_CHANGE,
        f"饲养方案变更 - 耳标{livestock.ear_tag}",
        success_content,
        livestock_id,
    )

    return {
        "success": True,
        "plan_id": plan.id,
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


def execute_feeding_instruction(db: Session, instruction_id: int) -> Optional[FeedingInstruction]:
    instruction = db.query(FeedingInstruction).filter(FeedingInstruction.id == instruction_id).first()
    if not instruction:
        return None
    instruction.status = FeedingInstructionStatus.EXECUTED
    instruction.executed_at = datetime.utcnow()
    db.commit()
    db.refresh(instruction)
    return instruction

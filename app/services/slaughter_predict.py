from datetime import datetime, timedelta
from typing import List, Optional, Tuple, Dict, Any
from sqlalchemy.orm import Session
from app.models import (
    Livestock, GrowthRecord, SlaughterPrediction, MarketOrder, RestockPlan, User, Todo,
)
from app.utils.enums import (
    LivestockBreed, LivestockStatus, SlaughterPredictionStatus,
    RestockPlanStatus, UserRole, NotificationType,
    TodoCategory, TodoStatus, AlertUrgency,
)
from app.services.notifier import push_to_role, push_to_multiple_roles, push_notification


TARGET_SLAUGHTER_WEIGHT = {
    LivestockBreed.CATTLE: 500.0,
    LivestockBreed.SHEEP: 50.0,
    LivestockBreed.PIG: 110.0,
    LivestockBreed.CHICKEN: 2.5,
}

GROWTH_CYCLE_DAYS = {
    LivestockBreed.CATTLE: 540,
    LivestockBreed.SHEEP: 180,
    LivestockBreed.PIG: 180,
    LivestockBreed.CHICKEN: 56,
}


def get_date_only(dt: datetime) -> datetime:
    return datetime(dt.year, dt.month, dt.day)


def predict_slaughter_date(
    livestock: Livestock, growth_records: List[GrowthRecord]
) -> Tuple[datetime, float, float]:
    target_weight = TARGET_SLAUGHTER_WEIGHT.get(livestock.breed, 100.0)
    default_cycle = GROWTH_CYCLE_DAYS.get(livestock.breed, 200)

    if len(growth_records) >= 2:
        recent = growth_records[:min(len(growth_records), 10)]
        avg_daily_gain = sum(r.daily_gain or 0 for r in recent) / len(recent)
        if avg_daily_gain <= 0:
            avg_daily_gain = livestock.weight / max((datetime.utcnow() - livestock.birth_date).days, 1)

        remaining_weight = target_weight - livestock.weight
        if remaining_weight <= 0:
            return datetime.utcnow(), target_weight, 0.95

        days_to_target = remaining_weight / avg_daily_gain
        confidence = min(0.95, 0.5 + (len(growth_records) * 0.05))
        predicted_date = datetime.utcnow() + timedelta(days=int(days_to_target))
    else:
        age_days = (datetime.utcnow() - livestock.birth_date).days
        remaining_days = max(default_cycle - age_days, 0)
        predicted_date = datetime.utcnow() + timedelta(days=remaining_days)
        avg_daily_gain = livestock.weight / max(age_days, 1)
        confidence = 0.3

    return predicted_date, target_weight, confidence


async def run_daily_slaughter_prediction(db: Session) -> List[SlaughterPrediction]:
    today = get_date_only(datetime.utcnow())
    active_livestock = (
        db.query(Livestock)
        .filter(Livestock.status == LivestockStatus.ACTIVE)
        .all()
    )

    predictions = []
    prediction_summaries = []

    for livestock in active_livestock:
        existing = (
            db.query(SlaughterPrediction)
            .filter(
                SlaughterPrediction.livestock_id == livestock.id,
                SlaughterPrediction.calculation_date >= today,
                SlaughterPrediction.calculation_date < today + timedelta(days=1),
            )
            .first()
        )
        if existing:
            continue

        growth_records = (
            db.query(GrowthRecord)
            .filter(GrowthRecord.livestock_id == livestock.id)
            .order_by(GrowthRecord.recorded_date.desc())
            .all()
        )

        predicted_date, predicted_weight, confidence = predict_slaughter_date(livestock, growth_records)

        prediction = SlaughterPrediction(
            livestock_id=livestock.id,
            predicted_date=predicted_date,
            predicted_weight=predicted_weight,
            confidence=confidence,
            status=SlaughterPredictionStatus.PREDICTED,
            calculation_date=today,
        )
        db.add(prediction)
        predictions.append(prediction)
        prediction_summaries.append({
            "ear_tag": livestock.ear_tag,
            "breed": livestock.breed.value,
            "predicted_date": predicted_date,
            "predicted_weight": predicted_weight,
            "confidence": confidence,
        })

    if predictions:
        db.commit()
        for p in predictions:
            db.refresh(p)

    await send_slaughter_prediction_notifications(db, prediction_summaries)

    return predictions


async def send_slaughter_prediction_notifications(db: Session, summaries: List[dict]):
    if not summaries:
        return

    by_breed = {}
    for s in summaries:
        breed = s["breed"]
        if breed not in by_breed:
            by_breed[breed] = []
        by_breed[breed].append(s)

    breed_qty = {k: len(v) for k, v in by_breed.items()}
    qty_desc = "、".join([f"{k} {v}头" for k, v in breed_qty.items()])

    title = f"出栏预测更新 - 共{len(summaries)}头"
    content = f"今日出栏预测完成，涉及{qty_desc}。"

    for breed, items in by_breed.items():
        detail_lines = []
        for item in items[:5]:
            detail_lines.append(
                f"耳标{item['ear_tag']}: 预计{item['predicted_date'].strftime('%Y-%m-%d')}出栏, "
                f"体重{item['predicted_weight']}kg, 置信度{item['confidence']:.0%}"
            )
        if len(items) > 5:
            detail_lines.append(f"...等{len(items)}头")
        content += f"\n[{breed}] " + "；".join(detail_lines)

    await push_to_multiple_roles(
        db,
        [UserRole.FARM_MANAGER, UserRole.BREEDER, UserRole.VET],
        NotificationType.SLAUGHTER_PREDICTION,
        title,
        content,
        None,
    )


async def check_restock_needs(db: Session) -> List[RestockPlan]:
    today = get_date_only(datetime.utcnow())

    predictions = (
        db.query(SlaughterPrediction)
        .filter(SlaughterPrediction.status == SlaughterPredictionStatus.PREDICTED)
        .all()
    )

    predictions_by_breed = {}
    for p in predictions:
        livestock = db.query(Livestock).filter(Livestock.id == p.livestock_id).first()
        if livestock:
            if livestock.breed not in predictions_by_breed:
                predictions_by_breed[livestock.breed] = []
            predictions_by_breed[livestock.breed].append(p)

    pending_orders = db.query(MarketOrder).filter(MarketOrder.status == "pending").all()
    orders_by_breed = {}
    for order in pending_orders:
        if order.breed not in orders_by_breed:
            orders_by_breed[order.breed] = 0
        unfulfilled = order.required_quantity - order.fulfilled_quantity
        orders_by_breed[order.breed] = orders_by_breed.get(order.breed, 0) + unfulfilled

    restock_plans = []
    for breed, order_qty in orders_by_breed.items():
        predicted_qty = len(predictions_by_breed.get(breed, []))
        if predicted_qty < order_qty:
            deficit = order_qty - predicted_qty

            existing_plan = (
                db.query(RestockPlan)
                .filter(
                    RestockPlan.breed == breed,
                    RestockPlan.created_at >= today,
                    RestockPlan.created_at < today + timedelta(days=1),
                    RestockPlan.status.in_([RestockPlanStatus.DRAFT, RestockPlanStatus.APPROVED]),
                )
                .first()
            )
            if existing_plan:
                continue

            cycle_days = GROWTH_CYCLE_DAYS.get(breed, 200)
            target_date = datetime.utcnow() + timedelta(days=cycle_days)

            matching_order = next(
                (o for o in pending_orders if o.breed == breed), None
            )

            plan = RestockPlan(
                breed=breed,
                quantity=deficit,
                reason=f"预估出栏量{predicted_qty}头低于市场订单需求{order_qty}头，缺口{deficit}头",
                status=RestockPlanStatus.DRAFT,
                target_date=target_date,
                market_order_id=matching_order.id if matching_order else None,
            )
            db.add(plan)
            restock_plans.append(plan)

    if restock_plans:
        db.commit()
        for p in restock_plans:
            db.refresh(p)

        for plan in restock_plans:
            await push_to_multiple_roles(
                db,
                [UserRole.FARM_MANAGER, UserRole.BREEDER, UserRole.PROCUREMENT],
                NotificationType.RESTOCK_PLAN,
                f"补栏计划已生成 - {plan.breed.value}",
                plan.reason,
                plan.id,
            )

    return restock_plans


def get_slaughter_summary(
    db: Session,
    start_date: Optional[datetime] = None,
    end_date: Optional[datetime] = None,
    breed: Optional[LivestockBreed] = None,
) -> Dict[str, Any]:
    today = datetime.utcnow()
    if not start_date:
        start_date = today
    if not end_date:
        end_date = today + timedelta(days=365)

    predictions = (
        db.query(SlaughterPrediction)
        .filter(
            SlaughterPrediction.predicted_date >= get_date_only(start_date),
            SlaughterPrediction.predicted_date < get_date_only(end_date) + timedelta(days=1),
        )
        .all()
    )
    if breed:
        predictions = [p for p in predictions if (
            db.query(Livestock).filter(Livestock.id == p.livestock_id).first()
        ).breed == breed]

    pred_by_breed: Dict = {}
    pred_ids = []
    for p in predictions:
        pred_ids.append(p.id)
        lv = db.query(Livestock).filter(Livestock.id == p.livestock_id).first()
        if not lv:
            continue
        if lv.breed not in pred_by_breed:
            pred_by_breed[lv.breed] = {"count": 0, "weight": 0.0, "predictions": []}
        pred_by_breed[lv.breed]["count"] += 1
        pred_by_breed[lv.breed]["weight"] += p.predicted_weight
        pred_by_breed[lv.breed]["predictions"].append(p.id)

    orders = (
        db.query(MarketOrder)
        .filter(
            MarketOrder.required_by_date >= start_date,
            MarketOrder.required_by_date <= end_date,
        )
        .all()
    )
    if breed:
        orders = [o for o in orders if o.breed == breed]

    orders_by_breed: Dict = {}
    for o in orders:
        if o.breed not in orders_by_breed:
            orders_by_breed[o.breed] = {"required": 0, "orders": []}
        orders_by_breed[o.breed]["required"] += (o.required_quantity - o.fulfilled_quantity)
        orders_by_breed[o.breed]["orders"].append(o.id)

    restock_plans = (
        db.query(RestockPlan)
        .filter(
            RestockPlan.target_date >= start_date,
            RestockPlan.target_date <= end_date,
        )
        .all()
    )
    if breed:
        restock_plans = [rp for rp in restock_plans if rp.breed == breed]

    plans_by_breed: Dict = {}
    for rp in restock_plans:
        if rp.breed not in plans_by_breed:
            plans_by_breed[rp.breed] = {"quantity": 0, "plans": []}
        plans_by_breed[rp.breed]["quantity"] += rp.quantity
        plans_by_breed[rp.breed]["plans"].append(rp.id)

    all_breeds = set(list(pred_by_breed.keys()) + list(orders_by_breed.keys()) + list(plans_by_breed.keys()))

    summary = []
    from app.schemas import SlaughterSummaryItem
    for b in all_breeds:
        pred = pred_by_breed.get(b, {"count": 0, "weight": 0.0})
        ord = orders_by_breed.get(b, {"required": 0, "orders": []})
        plan = plans_by_breed.get(b, {"quantity": 0, "plans": []})
        order_gap = max(0, ord["required"] - pred["count"])
        summary.append({
            "breed": b.value,
            "predicted_count": pred["count"],
            "total_predicted_weight": round(pred["weight"], 2),
            "order_required_count": ord["required"],
            "order_gap": order_gap,
            "restock_planned_count": plan["quantity"],
            "restock_plans": plan["plans"],
            "market_orders": ord["orders"],
        })

    return {
        "start_date": start_date,
        "end_date": end_date,
        "summary": summary,
        "predictions": predictions,
    }


async def approve_restock_plan(
    db: Session, plan_id: int, approved_by_id: int
) -> Optional[RestockPlan]:
    plan = db.query(RestockPlan).filter(RestockPlan.id == plan_id).first()
    if not plan:
        return None
    if plan.status != RestockPlanStatus.DRAFT:
        return plan

    plan.status = RestockPlanStatus.APPROVED
    plan.approved_by = approved_by_id
    plan.approved_at = datetime.utcnow()
    db.flush()

    approver = db.query(User).filter(User.id == approved_by_id).first()

    title = f"补栏计划审批通过 - {plan.breed.value}"
    content = (
        f"补栏计划#{plan.id}已由{approver.name if approver else f'用户#{approved_by_id}'}审批通过\n"
        f"品种：{plan.breed.value}\n"
        f"数量：{plan.quantity}头\n"
        f"目标日期：{plan.target_date.strftime('%Y-%m-%d')}\n"
        f"原因：{plan.reason or '无'}"
    )

    await push_to_multiple_roles(
        db,
        [UserRole.FARM_MANAGER],
        NotificationType.RESTOCK_TASK,
        title,
        content,
        plan.id,
    )

    procurement_users = db.query(User).filter(User.role == UserRole.PROCUREMENT).all()
    for pu in procurement_users:
        todo = Todo(
            category=TodoCategory.LIVESTOCK_RESTOCK,
            title=f"采购任务：{plan.breed.value} 补栏 {plan.quantity}头",
            description=content,
            status=TodoStatus.PENDING,
            priority=AlertUrgency.HIGH if plan.quantity >= 50 else AlertUrgency.MEDIUM,
            related_id=plan.id,
            assignee_id=pu.id,
            created_by_id=approved_by_id,
            due_date=plan.target_date - timedelta(days=14),
        )
        db.add(todo)
        await push_notification(
            db, pu.id, NotificationType.RESTOCK_TASK,
            f"【采购待办】{plan.breed.value} 补栏 {plan.quantity}头",
            f"请于{todo.due_date.strftime('%Y-%m-%d') if todo.due_date else '尽快'}前完成采购。\n{content}",
            plan.id,
        )

    breeder_users = db.query(User).filter(User.role == UserRole.BREEDER).all()
    for bu in breeder_users:
        await push_notification(
            db, bu.id, NotificationType.RESTOCK_TASK,
            f"【饲养准备】{plan.breed.value} 新补栏 {plan.quantity}头",
            f"补栏计划#{plan.id}已通过，将于{plan.target_date.strftime('%Y-%m-%d')}前后到位。\n请提前准备栏舍、饲料和疫苗接种方案。\n{content}",
            plan.id,
        )

    db.commit()
    db.refresh(plan)
    return plan

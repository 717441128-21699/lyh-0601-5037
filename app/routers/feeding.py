from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session
from app.database import get_db
from app.models import Livestock, FeedInventory, FeedingPlan, FeedingInstruction
from app.schemas import (
    LivestockCreate, LivestockOut,
    FeedInventoryCreate, FeedInventoryOut,
    FeedingPlanCreate, FeedingPlanOut, FeedingPlanUpdate, FeedingPlanDetailOut,
    FeedingInstructionOut,
    GenerateFeedingInstructionRequest,
    FeedInventoryLogOut,
)
from app.services.feeding_plan import (
    generate_feeding_instructions, get_livestock_feeding_plan,
    list_feeding_instructions, execute_feeding_instruction,
    create_feeding_plan as svc_create_plan,
    update_feeding_plan as svc_update_plan,
    disable_feeding_plan as svc_disable_plan,
    list_feeding_plans as svc_list_plans,
    get_feeding_plan_detail as svc_get_plan_detail,
    get_feed_inventory_logs,
)
from app.services.inventory_service import (
    restock_feed as svc_restock_feed,
)
from app.utils.enums import FeedingInstructionStatus, FeedingPlanStatus, LivestockBreed, InventoryOperationType

router = APIRouter(prefix="/livestock", tags=["牲畜管理"])


@router.post("/", response_model=LivestockOut, summary="注册牲畜")
def create_livestock(data: LivestockCreate, db: Session = Depends(get_db)):
    existing = db.query(Livestock).filter(Livestock.ear_tag == data.ear_tag).first()
    if existing:
        raise HTTPException(status_code=400, detail=f"耳标{data.ear_tag}已存在")
    livestock = Livestock(**data.model_dump())
    db.add(livestock)
    db.commit()
    db.refresh(livestock)
    return livestock


@router.get("/", response_model=List[LivestockOut], summary="查询牲畜列表")
def list_livestock(
    breed: Optional[str] = None,
    status: Optional[str] = None,
    db: Session = Depends(get_db),
):
    query = db.query(Livestock)
    if breed:
        query = query.filter(Livestock.breed == breed)
    if status:
        query = query.filter(Livestock.status == status)
    return query.all()


@router.get("/{livestock_id}", response_model=LivestockOut, summary="查询牲畜详情")
def get_livestock(livestock_id: int, db: Session = Depends(get_db)):
    livestock = db.query(Livestock).filter(Livestock.id == livestock_id).first()
    if not livestock:
        raise HTTPException(status_code=404, detail="牲畜不存在")
    return livestock


@router.put("/{livestock_id}/weight", response_model=LivestockOut, summary="更新牲畜体重")
def update_weight(livestock_id: int, weight: float, db: Session = Depends(get_db)):
    livestock = db.query(Livestock).filter(Livestock.id == livestock_id).first()
    if not livestock:
        raise HTTPException(status_code=404, detail="牲畜不存在")
    livestock.weight = weight
    db.commit()
    db.refresh(livestock)
    return livestock


router_feed = APIRouter(prefix="/feed", tags=["饲料库存"])


@router_feed.post("/", response_model=FeedInventoryOut, summary="添加饲料库存")
def create_feed(data: FeedInventoryCreate, db: Session = Depends(get_db)):
    feed = FeedInventory(**data.model_dump())
    db.add(feed)
    db.commit()
    db.refresh(feed)
    return feed


@router_feed.get("/", response_model=List[FeedInventoryOut], summary="查询饲料库存列表")
def list_feed(db: Session = Depends(get_db)):
    return db.query(FeedInventory).all()


@router_feed.get("/logs", response_model=List[FeedInventoryLogOut], summary="查询饲料库存流水")
def list_feed_logs(
    feed_id: Optional[int] = Query(None),
    operation_type: Optional[InventoryOperationType] = Query(None),
    limit: int = 100,
    db: Session = Depends(get_db),
):
    return get_feed_inventory_logs(db, feed_id=feed_id, limit=limit)


@router_feed.get("/{feed_id}", response_model=FeedInventoryOut, summary="查询饲料库存详情")
def get_feed(feed_id: int, db: Session = Depends(get_db)):
    feed = db.query(FeedInventory).filter(FeedInventory.id == feed_id).first()
    if not feed:
        raise HTTPException(status_code=404, detail="饲料不存在")
    return feed


@router_feed.post("/{feed_id}/restock", response_model=FeedInventoryOut, summary="饲料补货入库")
async def restock_feed_endpoint(
    feed_id: int,
    quantity_kg: float,
    operator_id: Optional[int] = None,
    remark: Optional[str] = None,
    db: Session = Depends(get_db),
):
    feed = svc_restock_feed(db, feed_id, quantity_kg, operator_id=operator_id, remark=remark)
    if not feed:
        raise HTTPException(status_code=404, detail="饲料不存在")
    return feed


router_plan = APIRouter(prefix="/feeding-plan", tags=["饲养方案"])


@router_plan.post("/", response_model=FeedingPlanOut, summary="创建饲养方案")
async def create_feeding_plan_endpoint(data: FeedingPlanCreate, db: Session = Depends(get_db)):
    return await svc_create_plan(db, data)


@router_plan.get("/", response_model=List[FeedingPlanOut], summary="查询饲养方案列表")
def list_feeding_plans_endpoint(
    breed: Optional[LivestockBreed] = Query(None),
    status: Optional[FeedingPlanStatus] = Query(None),
    db: Session = Depends(get_db),
):
    return svc_list_plans(db, breed=breed, status=status)


@router_plan.get("/livestock/{livestock_id}", response_model=FeedingPlanOut, summary="查询牲畜当前最优饲养方案")
def get_current_plan(livestock_id: int, db: Session = Depends(get_db)):
    plan = get_livestock_feeding_plan(db, livestock_id)
    if not plan:
        raise HTTPException(status_code=404, detail="未找到匹配的饲养方案")
    return plan


@router_plan.get("/{plan_id}", response_model=FeedingPlanDetailOut, summary="查询饲养方案详情(含变更历史)")
def get_feeding_plan_endpoint(plan_id: int, db: Session = Depends(get_db)):
    plan = svc_get_plan_detail(db, plan_id)
    if not plan:
        raise HTTPException(status_code=404, detail="方案不存在")
    return plan


@router_plan.put("/{plan_id}", response_model=FeedingPlanOut, summary="调整饲养方案(自动递增版本)")
async def update_feeding_plan_endpoint(
    plan_id: int,
    data: FeedingPlanUpdate,
    db: Session = Depends(get_db),
):
    plan = await svc_update_plan(db, plan_id, data)
    if not plan:
        raise HTTPException(status_code=404, detail="方案不存在或已停用")
    return plan


@router_plan.put("/{plan_id}/disable", response_model=FeedingPlanOut, summary="停用饲养方案")
async def disable_feeding_plan_endpoint(
    plan_id: int,
    operator_id: Optional[int] = None,
    reason: Optional[str] = None,
    db: Session = Depends(get_db),
):
    plan = await svc_disable_plan(db, plan_id, operator_id=operator_id, reason=reason)
    if not plan:
        raise HTTPException(status_code=404, detail="方案不存在")
    return plan


router_instruction = APIRouter(prefix="/feeding-instruction", tags=["喂食指令"])


@router_instruction.post("/generate", summary="根据饲养方案自动生成喂食指令")
async def generate_instructions(data: GenerateFeedingInstructionRequest, db: Session = Depends(get_db)):
    result = await generate_feeding_instructions(db, data.livestock_id)
    if not result["success"]:
        raise HTTPException(status_code=400, detail=result)
    return result


@router_instruction.get("/{livestock_id}", response_model=List[FeedingInstructionOut], summary="查询喂食指令列表")
def get_instructions(
    livestock_id: int,
    status: Optional[FeedingInstructionStatus] = None,
    db: Session = Depends(get_db),
):
    return list_feeding_instructions(db, livestock_id, status)


@router_instruction.put("/{instruction_id}/execute", response_model=FeedingInstructionOut, summary="执行喂食指令")
def mark_executed(
    instruction_id: int,
    executor_id: Optional[int] = None,
    db: Session = Depends(get_db),
):
    instruction = execute_feeding_instruction(db, instruction_id, executor_id=executor_id)
    if not instruction:
        raise HTTPException(status_code=404, detail="喂食指令不存在")
    return instruction

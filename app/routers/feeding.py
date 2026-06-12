from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from app.database import get_db
from app.models import Livestock, FeedInventory, FeedingPlan, FeedingInstruction
from app.schemas import (
    LivestockCreate, LivestockOut,
    FeedInventoryCreate, FeedInventoryOut,
    FeedingPlanCreate, FeedingPlanOut,
    FeedingInstructionOut,
    GenerateFeedingInstructionRequest,
)
from app.services.feeding_plan import (
    generate_feeding_instructions, get_livestock_feeding_plan,
    list_feeding_instructions, execute_feeding_instruction,
)
from app.utils.enums import FeedingInstructionStatus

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


@router_feed.get("/{feed_id}", response_model=FeedInventoryOut, summary="查询饲料库存详情")
def get_feed(feed_id: int, db: Session = Depends(get_db)):
    feed = db.query(FeedInventory).filter(FeedInventory.id == feed_id).first()
    if not feed:
        raise HTTPException(status_code=404, detail="饲料不存在")
    return feed


@router_feed.put("/{feed_id}/restock", response_model=FeedInventoryOut, summary="饲料补货入库")
def restock_feed(feed_id: int, quantity_kg: float, db: Session = Depends(get_db)):
    feed = db.query(FeedInventory).filter(FeedInventory.id == feed_id).first()
    if not feed:
        raise HTTPException(status_code=404, detail="饲料不存在")
    feed.stock_kg += quantity_kg
    db.commit()
    db.refresh(feed)
    return feed


router_plan = APIRouter(prefix="/feeding-plan", tags=["饲养方案"])


@router_plan.post("/", response_model=FeedingPlanOut, summary="创建饲养方案模板")
def create_feeding_plan(data: FeedingPlanCreate, db: Session = Depends(get_db)):
    plan = FeedingPlan(**data.model_dump())
    db.add(plan)
    db.commit()
    db.refresh(plan)
    return plan


@router_plan.get("/", response_model=List[FeedingPlanOut], summary="查询饲养方案列表")
def list_feeding_plans(breed: Optional[str] = None, db: Session = Depends(get_db)):
    query = db.query(FeedingPlan)
    if breed:
        query = query.filter(FeedingPlan.breed == breed)
    return query.all()


@router_plan.get("/livestock/{livestock_id}", response_model=FeedingPlanOut, summary="查询牲畜当前最优饲养方案")
def get_current_plan(livestock_id: int, db: Session = Depends(get_db)):
    plan = get_livestock_feeding_plan(db, livestock_id)
    if not plan:
        raise HTTPException(status_code=404, detail="未找到匹配的饲养方案")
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
def mark_executed(instruction_id: int, db: Session = Depends(get_db)):
    instruction = execute_feeding_instruction(db, instruction_id)
    if not instruction:
        raise HTTPException(status_code=404, detail="喂食指令不存在")
    return instruction

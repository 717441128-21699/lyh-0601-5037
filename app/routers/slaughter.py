from typing import List, Optional
from datetime import datetime
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session
from app.database import get_db
from app.models import (
    GrowthRecord, SlaughterPrediction, MarketOrder, RestockPlan, Livestock,
)
from app.schemas import (
    GrowthRecordCreate, GrowthRecordOut,
    SlaughterPredictionOut,
    MarketOrderCreate, MarketOrderOut,
    RestockPlanOut, RestockPlanApprove,
    SlaughterSummaryOut,
)
from app.services.slaughter_predict import (
    run_daily_slaughter_prediction, check_restock_needs,
    get_slaughter_summary, approve_restock_plan as svc_approve_plan,
)
from app.utils.enums import RestockPlanStatus, LivestockBreed

router_growth = APIRouter(prefix="/growth", tags=["生长记录"])


@router_growth.post("/", response_model=GrowthRecordOut, summary="录入生长数据")
def create_growth_record(data: GrowthRecordCreate, db: Session = Depends(get_db)):
    livestock = db.query(Livestock).filter(Livestock.id == data.livestock_id).first()
    if not livestock:
        raise HTTPException(status_code=404, detail="牲畜不存在")

    livestock.weight = data.weight

    record = GrowthRecord(**data.model_dump())
    db.add(record)
    db.commit()
    db.refresh(record)
    return record


@router_growth.get("/{livestock_id}", response_model=List[GrowthRecordOut], summary="查询生长记录")
def list_growth_records(livestock_id: int, db: Session = Depends(get_db)):
    return (
        db.query(GrowthRecord)
        .filter(GrowthRecord.livestock_id == livestock_id)
        .order_by(GrowthRecord.recorded_date.desc())
        .all()
    )


router_prediction = APIRouter(prefix="/slaughter-prediction", tags=["出栏预测"])


@router_prediction.post("/run", summary="执行每日出栏预测（凌晨定时任务）")
async def run_prediction(db: Session = Depends(get_db)):
    predictions = await run_daily_slaughter_prediction(db)
    restock_plans = await check_restock_needs(db)
    return {
        "predictions_generated": len(predictions),
        "restock_plans_generated": len(restock_plans),
        "predictions": [
            {
                "id": p.id,
                "livestock_id": p.livestock_id,
                "predicted_date": p.predicted_date,
                "predicted_weight": p.predicted_weight,
                "confidence": p.confidence,
            }
            for p in predictions
        ],
        "restock_plans": [
            {
                "id": r.id,
                "breed": r.breed.value,
                "quantity": r.quantity,
                "reason": r.reason,
            }
            for r in restock_plans
        ],
    }


@router_prediction.get("/summary", response_model=SlaughterSummaryOut, summary="出栏预测汇总（按品种+日期范围）")
def get_prediction_summary(
    start_date: Optional[datetime] = Query(None, description="预测出栏起始日期"),
    end_date: Optional[datetime] = Query(None, description="预测出栏结束日期"),
    breed: Optional[LivestockBreed] = Query(None, description="品种过滤"),
    db: Session = Depends(get_db),
):
    result = get_slaughter_summary(db, start_date=start_date, end_date=end_date, breed=breed)
    return result


@router_prediction.get("/", response_model=List[SlaughterPredictionOut], summary="查询出栏预测列表")
def list_predictions(
    livestock_id: Optional[int] = None,
    db: Session = Depends(get_db),
):
    query = db.query(SlaughterPrediction)
    if livestock_id:
        query = query.filter(SlaughterPrediction.livestock_id == livestock_id)
    return query.order_by(SlaughterPrediction.calculated_at.desc()).all()


@router_prediction.get("/{prediction_id}", response_model=SlaughterPredictionOut, summary="查询出栏预测详情")
def get_prediction(prediction_id: int, db: Session = Depends(get_db)):
    prediction = db.query(SlaughterPrediction).filter(SlaughterPrediction.id == prediction_id).first()
    if not prediction:
        raise HTTPException(status_code=404, detail="出栏预测不存在")
    return prediction


router_order = APIRouter(prefix="/market-order", tags=["市场订单"])


@router_order.post("/", response_model=MarketOrderOut, summary="创建市场订单")
def create_market_order(data: MarketOrderCreate, db: Session = Depends(get_db)):
    order = MarketOrder(**data.model_dump())
    db.add(order)
    db.commit()
    db.refresh(order)
    return order


@router_order.get("/", response_model=List[MarketOrderOut], summary="查询市场订单列表")
def list_market_orders(status: Optional[str] = None, db: Session = Depends(get_db)):
    query = db.query(MarketOrder)
    if status:
        query = query.filter(MarketOrder.status == status)
    return query.order_by(MarketOrder.created_at.desc()).all()


@router_order.get("/{order_id}", response_model=MarketOrderOut, summary="查询市场订单详情")
def get_market_order(order_id: int, db: Session = Depends(get_db)):
    order = db.query(MarketOrder).filter(MarketOrder.id == order_id).first()
    if not order:
        raise HTTPException(status_code=404, detail="市场订单不存在")
    return order


router_restock = APIRouter(prefix="/restock-plan", tags=["补栏计划"])


@router_restock.get("/", response_model=List[RestockPlanOut], summary="查询补栏计划列表")
def list_restock_plans(
    breed: Optional[LivestockBreed] = Query(None),
    status: Optional[RestockPlanStatus] = Query(None),
    db: Session = Depends(get_db),
):
    query = db.query(RestockPlan)
    if breed:
        query = query.filter(RestockPlan.breed == breed)
    if status:
        query = query.filter(RestockPlan.status == status)
    return query.order_by(RestockPlan.created_at.desc()).all()


@router_restock.get("/{plan_id}", response_model=RestockPlanOut, summary="查询补栏计划详情")
def get_restock_plan(plan_id: int, db: Session = Depends(get_db)):
    plan = db.query(RestockPlan).filter(RestockPlan.id == plan_id).first()
    if not plan:
        raise HTTPException(status_code=404, detail="补栏计划不存在")
    return plan


@router_restock.put("/{plan_id}/approve", response_model=RestockPlanOut, summary="审批补栏计划（采购+饲养员待办自动创建）")
async def approve_restock_plan_endpoint(plan_id: int, data: RestockPlanApprove, db: Session = Depends(get_db)):
    plan = await svc_approve_plan(db, plan_id, data.approved_by)
    if not plan:
        raise HTTPException(status_code=404, detail="补栏计划不存在或状态不允许审批")
    return plan

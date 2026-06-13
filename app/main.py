from contextlib import asynccontextmanager
from fastapi import FastAPI, Depends
from sqlalchemy.orm import Session
from app.database import engine, Base, get_db
from app.routers import feeding, health, vaccine, slaughter, notification
from app.services.scheduler import (
    start_scheduler, get_scheduler_info,
    trigger_slaughter_prediction_now,
)


@asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(bind=engine)
    start_scheduler()
    yield


app = FastAPI(
    title="智慧畜牧养殖全流程与动物健康调度系统",
    description="电子耳标牲畜管理、智能饲养方案、健康预警调度、疫苗库存管理、出栏预测与补栏计划",
    version="1.0.0",
    lifespan=lifespan,
)

app.include_router(feeding.router, prefix="/api")
app.include_router(feeding.router_feed, prefix="/api")
app.include_router(feeding.router_plan, prefix="/api")
app.include_router(feeding.router_instruction, prefix="/api")
app.include_router(health.router, prefix="/api")
app.include_router(health.router_alert, prefix="/api")
app.include_router(vaccine.router, prefix="/api")
app.include_router(vaccine.router_restock, prefix="/api")
app.include_router(vaccine.router_vaccination, prefix="/api")
app.include_router(slaughter.router_growth, prefix="/api")
app.include_router(slaughter.router_prediction, prefix="/api")
app.include_router(slaughter.router_order, prefix="/api")
app.include_router(slaughter.router_restock, prefix="/api")
app.include_router(notification.router_user, prefix="/api")
app.include_router(notification.router_notification, prefix="/api")


@app.get("/", tags=["系统"])
def root():
    return {
        "system": "智慧畜牧养殖全流程与动物健康调度系统",
        "version": "1.0.0",
        "docs": "/docs",
    }


@app.get("/health-check", tags=["系统"])
def health_check():
    return {"status": "ok"}


@app.get("/scheduler/status", tags=["系统调度"])
def get_scheduler_status():
    return get_scheduler_info()


@app.post("/scheduler/trigger-slaughter", tags=["系统调度"])
def trigger_slaughter_now():
    return trigger_slaughter_prediction_now()


from contextlib import asynccontextmanager
from fastapi import FastAPI
from app.database import engine, Base
from app.migrations import migrate_sqlite_tables
from app.routers import feeding, health, vaccine, slaughter, notification, todo
from app.services.scheduler import (
    start_scheduler, get_scheduler_info,
    trigger_slaughter_prediction_now,
    trigger_alert_escalation_now,
    trigger_low_stock_check_now,
)


@asynccontextmanager
async def lifespan(app: FastAPI):
    migrate_sqlite_tables()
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
app.include_router(todo.router_todo, prefix="/api")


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


@app.post("/scheduler/trigger-alert-escalation", tags=["系统调度"])
def trigger_alert_escalation():
    return trigger_alert_escalation_now()


@app.post("/scheduler/trigger-low-stock-check", tags=["系统调度"])
def trigger_low_stock_check():
    return trigger_low_stock_check_now()


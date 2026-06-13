import logging
from datetime import datetime
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
from app.database import SessionLocal
from app.services.slaughter_predict import run_daily_slaughter_prediction, check_restock_needs

logger = logging.getLogger(__name__)


async def daily_slaughter_job():
    db = SessionLocal()
    try:
        logger.info(f"[{datetime.utcnow()}] 开始执行每日出栏预测任务")
        predictions = await run_daily_slaughter_prediction(db)
        restock_plans = await check_restock_needs(db)
        logger.info(
            f"每日出栏预测任务完成: 生成{len(predictions)}条预测, "
            f"{len(restock_plans)}条补栏计划"
        )
        return {
            "predictions": len(predictions),
            "restock_plans": len(restock_plans),
            "timestamp": str(datetime.utcnow()),
        }
    except Exception as e:
        logger.error(f"每日出栏预测任务执行失败: {e}", exc_info=True)
        return {"error": str(e)}
    finally:
        db.close()


scheduler = AsyncIOScheduler(timezone="Asia/Shanghai")


def start_scheduler():
    scheduler.add_job(
        daily_slaughter_job,
        trigger=CronTrigger(hour=0, minute=0, second=0),
        id="daily_slaughter_prediction",
        replace_existing=True,
        name="每日凌晨出栏预测",
    )
    scheduler.start()
    logger.info("APScheduler 已启动，每日00:00执行出栏预测")


def get_scheduler_info():
    jobs = []
    for job in scheduler.get_jobs():
        jobs.append({
            "id": job.id,
            "name": job.name,
            "next_run_time": str(job.next_run_time) if job.next_run_time else None,
            "trigger": str(job.trigger),
        })
    return {
        "running": scheduler.running,
        "jobs": jobs,
    }


def trigger_slaughter_prediction_now():
    job = scheduler.get_job("daily_slaughter_prediction")
    if job:
        job.modify(next_run_time=datetime.now())
        return {"status": "ok", "message": "已触发立即执行出栏预测"}
    return {"status": "error", "message": "任务不存在"}

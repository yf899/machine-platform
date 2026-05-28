"""
定时采集任务
"""
import asyncio
import logging
from datetime import datetime

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.interval import IntervalTrigger
from sqlalchemy import select

from app.config import settings

logger = logging.getLogger(__name__)
scheduler = AsyncIOScheduler()


async def scheduled_collect_all():
    """定时对所有在线机器发起采集"""
    from app.database import AsyncSessionLocal
    from app.models import Machine
    from app.collector import collect_machine
    from app.security import decrypt_password
    from app.routers.machines import _apply_collect_result

    logger.info("定时采集任务开始...")
    async with AsyncSessionLocal() as db:
        result = await db.execute(
            select(Machine).where(Machine.is_deleted == False)
        )
        machines = result.scalars().all()

    semaphore = asyncio.Semaphore(settings.COLLECT_MAX_WORKERS)

    async def collect_one(m_id, m_ip, m_user, m_pwd_enc):
        async with semaphore:
            async with AsyncSessionLocal() as db:
                try:
                    res = await db.execute(select(Machine).where(Machine.id == m_id))
                    machine = res.scalar_one_or_none()
                    if not machine:
                        return
                    plain = decrypt_password(m_pwd_enc)
                    cr = await collect_machine(m_ip, m_user, plain)
                    _apply_collect_result(machine, cr)
                    machine.updated_at = datetime.utcnow()
                    await db.commit()
                except Exception as e:
                    logger.error(f"定时采集失败 {m_ip}: {e}")

    tasks = [collect_one(m.id, m.ip, m.username, m.password_enc) for m in machines]
    await asyncio.gather(*tasks, return_exceptions=True)
    logger.info(f"定时采集完成，共 {len(machines)} 台")


async def scheduled_cleanup_testcase_recycle_bin():
    """定时清理测例回收站中超过7天的数据。"""
    try:
        from app.routers.testcases import cleanup_expired_deleted_cases_job
        removed = await cleanup_expired_deleted_cases_job()
        if removed:
            logger.info(f"回收站清理完成，删除过期测例 {removed} 条")
    except Exception as e:
        logger.error(f"回收站清理任务失败: {e}")


async def scheduled_compact_cert_reports():
    """定时执行认证报告瘦身：2天前报告转为路径存储。"""
    try:
        from app.routers.cert import compact_old_reports_job
        moved = await compact_old_reports_job()
        if moved:
            logger.info(f"认证报告瘦身完成，迁移 {moved} 条")
    except Exception as e:
        logger.error(f"认证报告瘦身任务失败: {e}")


def start_scheduler():
    scheduler.add_job(
        scheduled_collect_all,
        trigger=IntervalTrigger(minutes=settings.COLLECT_INTERVAL_MINUTES),
        id="collect_all",
        replace_existing=True,
    )
    scheduler.add_job(
        scheduled_cleanup_testcase_recycle_bin,
        trigger=IntervalTrigger(hours=1),
        id="cleanup_testcase_recycle_bin",
        replace_existing=True,
    )
    scheduler.add_job(
        scheduled_compact_cert_reports,
        trigger=IntervalTrigger(hours=1),
        id="compact_cert_reports",
        replace_existing=True,
    )
    scheduler.start()
    logger.info(f"定时任务已启动：采集间隔 {settings.COLLECT_INTERVAL_MINUTES} 分钟，回收站/报告瘦身每1小时")



def stop_scheduler():
    if scheduler.running:
        scheduler.shutdown(wait=False)

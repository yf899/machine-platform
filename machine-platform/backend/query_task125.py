import asyncio
import sys
sys.stdout.reconfigure(encoding='utf-8')

from app.database import AsyncSessionLocal
from sqlalchemy import text

async def main():
    async with AsyncSessionLocal() as db:
        # 先查cert_task表结构
        res0 = await db.execute(text("PRAGMA table_info(cert_task)"))
        cols = res0.fetchall()
        print("cert_task columns:", [c[1] for c in cols])

        # 查cert_case_result表结构
        res0b = await db.execute(text("PRAGMA table_info(cert_case_result)"))
        cols2 = res0b.fetchall()
        print("cert_case_result columns:", [c[1] for c in cols2])

        # 查最近5个任务
        res2 = await db.execute(text(
            "SELECT id, status, started_at, finished_at, progress, passed_cases, failed_cases, skipped_cases "
            "FROM cert_task ORDER BY id DESC LIMIT 5"
        ))
        rows = res2.fetchall()
        print("\n最近5个任务:")
        for r in rows:
            print(f"  id={r[0]}, status={r[1]}, started_at={r[2]}, finished_at={r[3]}, progress={r[4]}, passed={r[5]}, failed={r[6]}, skip={r[7]}")

        # 查任务125的用例结果（不带error_msg）
        res3 = await db.execute(text(
            "SELECT id, case_id, status, result, started_at, finished_at FROM cert_case_result WHERE task_id=125 ORDER BY id"
        ))
        results = res3.fetchall()
        print(f"\n任务125用例结果({len(results)}条):")
        for r in results:
            print(f"  case_id={r[1]}, status={r[2]}, result={r[3]}, started={r[4]}, finished={r[5]}")

asyncio.run(main())

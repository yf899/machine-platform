import csv
import io
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Query, Body, HTTPException
from fastapi.responses import StreamingResponse
from sqlalchemy import select, func, delete
from sqlalchemy.ext.asyncio import AsyncSession
from typing import List, Optional

from app.auth import get_current_user
from app.database import get_db
from app.models import AuditLog, SystemUser
from app.schemas import AuditLogOut

router = APIRouter(prefix="/logs", tags=["操作日志"])


@router.get("")
async def list_logs(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
    current_user: SystemUser = Depends(get_current_user),
):
    total_r = await db.execute(select(func.count()).select_from(AuditLog))
    total = total_r.scalar()

    query = (
        select(AuditLog)
        .order_by(AuditLog.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    result = await db.execute(query)
    logs = result.scalars().all()

    return {
        "total": total,
        "page": page,
        "page_size": page_size,
        "items": [AuditLogOut.model_validate(l) for l in logs],
    }


# ── 批量删除 ──────────────────────────────────────────────────────────────────
@router.delete("/batch")
async def batch_delete_logs(
    ids: List[int] = Body(..., embed=True, description="要删除的日志ID列表"),
    db: AsyncSession = Depends(get_db),
    current_user: SystemUser = Depends(get_current_user),
):
    """批量删除指定ID的操作日志。"""
    if not ids:
        raise HTTPException(status_code=400, detail="ids不能为空")
    await db.execute(delete(AuditLog).where(AuditLog.id.in_(ids)))
    await db.commit()
    return {"code": 0, "deleted": len(ids)}


# ── 清空全部日志 ───────────────────────────────────────────────────────────────
@router.delete("/all")
async def delete_all_logs(
    db: AsyncSession = Depends(get_db),
    current_user: SystemUser = Depends(get_current_user),
):
    """清空全部操作日志。"""
    result = await db.execute(delete(AuditLog))
    await db.commit()
    return {"code": 0, "deleted": result.rowcount}


# ── 导出 CSV ──────────────────────────────────────────────────────────────────
ACTION_LABEL = {
    "create": "新增机器", "update": "修改机器", "delete": "删除机器",
    "refresh": "刷新采集", "restore": "恢复机器",
    "cert_create": "新建认证", "cert_cancel": "取消认证", "cert_delete": "删除认证",
    "cert_retry": "重新认证", "cert_clone": "复制认证",
    "testcase_create": "新建测例", "testcase_update": "修改测例",
    "testcase_delete": "删除测例", "testcase_rename": "重命名测例",
    "testsuite_create": "新建测试套", "testsuite_update": "修改测试套",
    "testsuite_delete": "删除测试套", "testsuite_clone_cases": "复制测例到套件",
}


def _fmt_time(t: Optional[datetime]) -> str:
    if t is None:
        return ""
    if t.tzinfo is None:
        t = t.replace(tzinfo=timezone.utc)
    return t.astimezone(timezone(datetime.now().astimezone().utcoffset())).strftime("%Y-%m-%d %H:%M:%S")


@router.get("/export")
async def export_logs_csv(
    ids: Optional[str] = Query(None, description="逗号分隔的ID列表；不传则导出全部"),
    db: AsyncSession = Depends(get_db),
    current_user: SystemUser = Depends(get_current_user),
):
    """导出操作日志为 CSV 文件。ids 为空则导出全部，否则只导出指定行。"""
    query = select(AuditLog).order_by(AuditLog.id.desc())
    if ids:
        id_list = [int(x.strip()) for x in ids.split(",") if x.strip().isdigit()]
        if id_list:
            query = query.where(AuditLog.id.in_(id_list))

    result = await db.execute(query)
    rows = result.scalars().all()

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["ID", "操作人", "操作类型", "操作对象IP", "目标名称", "详情", "操作时间"])
    for r in rows:
        writer.writerow([
            r.id,
            r.operator or "",
            ACTION_LABEL.get(r.action, r.action),
            r.target_ip or "",
            r.target_name or "",
            r.detail or "",
            _fmt_time(r.created_at),
        ])

    output.seek(0)
    filename = f"audit_log_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv"
    return StreamingResponse(
        iter([output.getvalue().encode("utf-8-sig")]),   # utf-8-sig 让 Excel 正确识别中文
        media_type="text/csv",
        headers={"Content-Disposition": f"attachment; filename={filename}"},
    )

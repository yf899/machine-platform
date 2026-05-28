"""
认证平台 API 路由
"""
import asyncio
import logging
import os
import re
import shutil
from uuid import uuid4
from datetime import datetime, timedelta
from typing import Optional, List


from fastapi import APIRouter, Depends, HTTPException, BackgroundTasks
from fastapi.responses import HTMLResponse, Response
from fastapi.security import HTTPBearer
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import get_current_user
from app.database import get_db, AsyncSessionLocal
from app.models import Machine, SystemUser, AuditLog, TestCase
from app.security import decrypt_password, decode_token
from app.cert_models import CertTask, CertCaseResult
from app.cert_engine import ALL_CASES, ALL_CASES_MAP, run_single_case, run_ai_judge_case
from app.cert_report import generate_report_html

router = APIRouter(prefix="/cert", tags=["认证平台"])
logger = logging.getLogger(__name__)

# ── raw_output 文件存储目录 ────────────────────────────────────────────────
# 普通测例：data/raw_output/{task_id}/{case_id}.log
# 长稳测例：data/raw_output/{task_id}/{case_id}.log（当前写入文件）
#           data/raw_output/{task_id}/{case_id}.part001.log  （超限后归档的分片，从001开始）
#           每个分片最大 10 MB，超限后关闭当前文件、归档重命名，开新文件继续写
_BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
RAW_OUTPUT_DIR = os.path.join(_BACKEND_DIR, "data", "raw_output")
REPORT_DIR = os.path.join(_BACKEND_DIR, "data", "reports")
REPORT_DB_RETENTION_DAYS = 2

# 单个日志分片最大字节数（10 MB）
_LOG_SPLIT_BYTES = 10 * 1024 * 1024



def _raw_output_path(task_id: int, case_id: str) -> str:
    """返回 raw_output 当前写入文件的绝对路径"""
    safe_case = case_id.replace("/", "_").replace("\\", "_")
    return os.path.join(RAW_OUTPUT_DIR, str(task_id), f"{safe_case}.log")


def _raw_output_dir(task_id: int) -> str:
    return os.path.join(RAW_OUTPUT_DIR, str(task_id))


def _write_raw_output(task_id: int, case_id: str, content: str) -> str:
    """将 raw_output 写入文件，返回相对路径（供数据库存储）"""
    path = _raw_output_path(task_id, case_id)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(content)
    # 存相对路径
    return os.path.relpath(path, _BACKEND_DIR).replace("\\", "/")


def _append_live_log(task_id: int, case_id: str, content: str) -> str:
    """长稳测例实时追加写日志，超过 _LOG_SPLIT_BYTES 自动分片归档。
    - 主文件：{case_id}.log（始终是当前写入文件）
    - 归档分片：{case_id}.part001.log, .part002.log, ...
    返回主文件相对路径（供数据库 raw_output_path 存储）。
    """
    safe_case = case_id.replace("/", "_").replace("\\", "_")
    task_dir = os.path.join(RAW_OUTPUT_DIR, str(task_id))
    os.makedirs(task_dir, exist_ok=True)
    main_path = os.path.join(task_dir, f"{safe_case}.log")

    # 检查当前主文件大小，超限则归档
    if os.path.exists(main_path):
        size = os.path.getsize(main_path)
        if size >= _LOG_SPLIT_BYTES:
            # 找下一个分片序号
            part_num = 1
            while os.path.exists(os.path.join(task_dir, f"{safe_case}.part{part_num:03d}.log")):
                part_num += 1
            archive_path = os.path.join(task_dir, f"{safe_case}.part{part_num:03d}.log")
            try:
                os.rename(main_path, archive_path)
            except Exception:
                pass  # 重命名失败则继续追加（不丢日志）

    # 追加写入主文件
    with open(main_path, "a", encoding="utf-8") as f:
        f.write(content)

    return os.path.relpath(main_path, _BACKEND_DIR).replace("\\", "/")


def _read_all_log_parts_sync(task_id: int, case_id: str) -> str:
    """读取某测例的所有分片日志（归档分片 + 当前主文件），按顺序合并。"""
    safe_case = case_id.replace("/", "_").replace("\\", "_")
    task_dir = os.path.join(RAW_OUTPUT_DIR, str(task_id))
    if not os.path.isdir(task_dir):
        return ""
    # 收集所有分片（part001, part002, ...）按序排列
    parts = sorted(
        [f for f in os.listdir(task_dir) if f.startswith(f"{safe_case}.part") and f.endswith(".log")]
    )
    main_file = f"{safe_case}.log"
    files = [os.path.join(task_dir, p) for p in parts]
    if os.path.exists(os.path.join(task_dir, main_file)):
        files.append(os.path.join(task_dir, main_file))
    segments = []
    for fp in files:
        try:
            with open(fp, "r", encoding="utf-8", errors="replace") as f:
                segments.append(f.read())
        except Exception:
            pass
    return "\n".join(segments)


def _read_raw_output_sync(cr) -> str:
    """从文件或数据库同步读取 raw_output（仅在后台线程/引擎中调用）"""
    if cr.raw_output_path:
        abs_path = os.path.join(_BACKEND_DIR, cr.raw_output_path)
        if os.path.exists(abs_path):
            try:
                # 尝试读取全部分片（长稳多分片场景）
                task_dir = os.path.dirname(abs_path)
                base = os.path.splitext(os.path.basename(abs_path))[0]
                parts = sorted([f for f in os.listdir(task_dir)
                                 if f.startswith(base + ".part") and f.endswith(".log")])
                if parts:
                    segments = []
                    for p in parts:
                        with open(os.path.join(task_dir, p), "r", encoding="utf-8", errors="replace") as f:
                            segments.append(f.read())
                    with open(abs_path, "r", encoding="utf-8", errors="replace") as f:
                        segments.append(f.read())
                    return "\n".join(segments)
                with open(abs_path, "r", encoding="utf-8", errors="replace") as f:
                    return f.read()
            except Exception:
                pass
    return cr.raw_output or ""


async def _read_raw_output(cr) -> str:
    """从文件或数据库异步读取 raw_output（不阻塞事件循环）"""
    if cr.raw_output_path:
        abs_path = os.path.join(_BACKEND_DIR, cr.raw_output_path)
        if os.path.exists(abs_path):
            try:
                loop = asyncio.get_event_loop()
                return await loop.run_in_executor(None, lambda: _read_raw_output_sync(cr))
            except Exception:
                pass
    return cr.raw_output or ""


def _delete_task_files(task_id: int):
    """删除任务对应的所有 raw_output 文件目录"""
    task_dir = os.path.join(RAW_OUTPUT_DIR, str(task_id))
    if os.path.isdir(task_dir):
        shutil.rmtree(task_dir, ignore_errors=True)


def _safe_name(name: str) -> str:
    if not name:
        return "unknown"
    cleaned = re.sub(r"[^\w\-\u4e00-\u9fff]+", "_", name).strip("_")
    return cleaned[:64] or "unknown"


def _report_rel_path(task_id: int, machine_name: str) -> str:
    filename = f"task_{task_id}_{_safe_name(machine_name)}.html"
    return os.path.join("data", "reports", filename).replace("\\", "/")


def _report_abs_path(report_rel_path: str) -> str:
    return os.path.join(_BACKEND_DIR, report_rel_path)


def _write_report_file(task_id: int, machine_name: str, html: str) -> str:
    rel_path = _report_rel_path(task_id, machine_name)
    abs_path = _report_abs_path(rel_path)
    os.makedirs(os.path.dirname(abs_path), exist_ok=True)
    with open(abs_path, "w", encoding="utf-8") as f:
        f.write(html)
    return rel_path


def _read_report_file(report_rel_path: Optional[str]) -> Optional[str]:
    if not report_rel_path:
        return None
    abs_path = _report_abs_path(report_rel_path)
    if not os.path.exists(abs_path):
        return None
    try:
        with open(abs_path, "r", encoding="utf-8", errors="replace") as f:
            return f.read()
    except Exception:
        return None


def _delete_report_file(report_rel_path: Optional[str]):
    if not report_rel_path:
        return
    abs_path = _report_abs_path(report_rel_path)
    try:
        if os.path.exists(abs_path):
            os.remove(abs_path)
    except Exception:
        pass


def _normalize_report_html(html: Optional[str]) -> str:
    """兼容旧报告内容，统一字段展示。"""
    if not html:
        return ""
    normalized = html
    normalized = normalized.replace("漫界® M50 (160TOPS/100TFLOPS)", "漫界® M50")
    return normalized


def _report_needs_rebuild(html: Optional[str]) -> bool:
    """识别历史报告模板（UTC 时间/旧芯片文案），触发重建。"""
    if not html:
        return True
    return (
        "漫界® M50 (160TOPS/100TFLOPS)" in html
        or "生成时间:" in html and "北京时间" not in html
        or " UTC" in html
    )


async def _build_report_html_for_task(db: AsyncSession, task: CertTask) -> str:
    res2 = await db.execute(
        select(CertCaseResult).where(CertCaseResult.task_id == task.id)
    )
    case_results = res2.scalars().all()

    async def _to_case_dict(c: CertCaseResult) -> dict:
        return {
            "case_id": c.case_id,
            "case_name": c.case_name,
            "result": c.result or "",
            "detail": c.detail or "",
            "raw_output": await _read_raw_output(c),
            "metrics": c.metrics or {},
            "error_msg": c.error_msg or "",
            "duration": c.duration or 0,
        }

    sorted_cases = sorted(case_results, key=lambda x: (x.sort_order if x.sort_order is not None else 9999, x.case_id))
    case_data = list(await asyncio.gather(*[_to_case_dict(c) for c in sorted_cases]))
    return generate_report_html(
        task_id=task.id,
        machine_name=task.machine_name,
        machine_ip=task.machine_ip,
        operator=task.operator,
        started_at=task.started_at,
        finished_at=task.finished_at,
        case_results=case_data,
        pkg_links=task.pkg_links,
    )


def _try_vacuum_db():

    """对 SQLite 执行 VACUUM 回收已删除数据占用的磁盘空间（同步，在线程池中调用）"""
    try:
        from app.config import settings
        import re as _re
        # 从 DATABASE_URL 提取文件路径：sqlite+aiosqlite:///path/to/file.db
        m = _re.search(r'sqlite[^:]*:///(.+)', settings.DATABASE_URL)
        if not m:
            return
        db_file = m.group(1)
        import sqlite3 as _sqlite3
        conn = _sqlite3.connect(db_file, timeout=30)
        conn.execute("VACUUM")
        conn.close()
    except Exception:
        pass


async def compact_old_reports_job() -> int:
    """定时任务：将2天前任务报告从数据库内容迁移为文件路径。"""
    threshold = datetime.utcnow() - timedelta(days=REPORT_DB_RETENTION_DAYS)
    async with AsyncSessionLocal() as db:
        rows = (await db.execute(
            select(CertTask).where(
                CertTask.is_deleted == False,
                CertTask.finished_at.is_not(None),
                CertTask.finished_at <= threshold,
                CertTask.report_html.is_not(None),
            )
        )).scalars().all()

        if not rows:
            return 0

        moved = 0
        for task in rows:
            html = task.report_html or ""
            if not html:
                continue
            report_path = task.report_path
            if not report_path or not os.path.exists(_report_abs_path(report_path)):
                report_path = _write_report_file(task.id, task.machine_name, html)
            task.report_path = report_path
            task.report_html = None
            task.updated_at = datetime.utcnow()
            moved += 1

        await db.commit()
        return moved


def _normalize_case_id(case_id: str) -> str:

    """将标准格式 TestCase_xxx 规范化为引擎使用的 TC001 格式。
    支持:
      TC001 / TC01 / TC1          -> TC001
      TestCase_001 / TestCase001  -> TC001
      TestCase_Lxxx               -> 原样保留（龙芯等自定义前缀带字母的）
      任何其他格式                 -> 原样保留（不做数字提取）
    注意：带自定义业务前缀的 ID（如 M50X86机器-TestCase_001）不做提取，原样返回。
    """
    import re
    # 已是纯 TCxxx 格式（不含其他字符）
    m = re.match(r'^TC(\d+)$', case_id, re.IGNORECASE)
    if m:
        return f"TC{int(m.group(1)):03d}"
    # 纯标准 TestCase_001 / TestCase001 格式（开头无其他业务前缀）
    m = re.match(r'^TestCase[_\-]?(\d+)$', case_id, re.IGNORECASE)
    if m:
        return f"TC{int(m.group(1)):03d}"
    # 其余（含自定义前缀、带字母后缀等）一律原样保留，不提取末尾数字
    return case_id


# ── 审计日志写入辅助函数 ───────────────────────────────────────────────────
async def _write_cert_audit(db: AsyncSession, operator: str, action: str,
                            ip: str = None, name: str = None, detail: str = None):
    log = AuditLog(
        operator=operator, action=action,
        target_ip=ip, target_name=name, detail=detail
    )
    db.add(log)
    await db.commit()

# ── Pydantic Schemas ──────────────────────────────────────────────────────

class CertTaskCreate(BaseModel):
    machine_id: int
    selected_cases: List[str]  # ["TC001","TC002",...]
    suite_id: Optional[int] = None    # 来源测试套ID
    suite_name: Optional[str] = None  # 来源测试套名称
    pkg_links: Optional[dict] = None  # {driver_url, firmware_url, runtime_url, algorithm_url, ...}
    operator: Optional[str] = None   # 覆盖登录用户名


class CertTaskOut(BaseModel):
    id: int
    machine_id: int
    machine_ip: str
    machine_name: str
    machine_cpu: Optional[str] = None
    machine_os: Optional[str] = None
    machine_kernel: Optional[str] = None
    machine_gpu: Optional[str] = None
    operator: str
    suite_id: Optional[int] = None
    suite_name: Optional[str] = None
    selected_cases: list
    pkg_links: Optional[dict] = None
    status: str
    total_cases: int
    passed_cases: int
    failed_cases: int
    skipped_cases: int
    current_case: Optional[str] = None
    progress: int
    started_at: Optional[datetime] = None
    finished_at: Optional[datetime] = None
    created_at: datetime

    model_config = {"from_attributes": True}


class CertCaseResultOut(BaseModel):
    id: int
    task_id: int
    case_id: str
    case_name: str
    status: str
    result: Optional[str] = None
    detail: Optional[str] = None
    raw_output: Optional[str] = None
    raw_output_size: Optional[int] = None   # 原始日志总字节数，用于前端判断是否分页加载
    metrics: Optional[dict] = None
    error_msg: Optional[str] = None
    duration: Optional[float] = None
    started_at: Optional[datetime] = None
    finished_at: Optional[datetime] = None

    model_config = {"from_attributes": True}


# ── 获取所有测试用例定义 ───────────────────────────────────────────────────
@router.get("/cases")
async def list_all_cases(current_user: SystemUser = Depends(get_current_user)):
    """获取平台支持的所有测试用例定义"""
    return {"code": 0, "data": ALL_CASES}


# ── 创建认证任务 ───────────────────────────────────────────────────────────
@router.post("/tasks", response_model=CertTaskOut)
async def create_cert_task(
    body: CertTaskCreate,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
    current_user: SystemUser = Depends(get_current_user),
):
    # 查找机器
    res = await db.execute(
        select(Machine).where(Machine.id == body.machine_id, Machine.is_deleted == False)
    )
    machine = res.scalar_one_or_none()
    if not machine:
        raise HTTPException(status_code=404, detail="机器不存在")

    # 将 TestCase_xxx 格式规范化（自定义测例 TestCase_Lxxx 保持原样）
    normalized_cases = [_normalize_case_id(c) for c in body.selected_cases]

    # 从数据库查自定义测例（用于验证和获取名称）
    from app.models import TestCase
    db_tc_rows = (await db.execute(
        select(TestCase).where(TestCase.case_id.in_(normalized_cases), TestCase.is_deleted == False)
    )).scalars().all()
    db_tc_map = {tc.case_id: tc for tc in db_tc_rows}

    # 验证：在 ALL_CASES_MAP 或 数据库自定义测例中存在即合法
    invalid_pairs = [
        (orig, norm)
        for orig, norm in zip(body.selected_cases, normalized_cases)
        if norm not in ALL_CASES_MAP and norm not in db_tc_map
    ]
    if invalid_pairs:
        desc = ", ".join(f"{orig}→{norm}" for orig, norm in invalid_pairs)
        valid_ids = list(ALL_CASES_MAP.keys())
        raise HTTPException(
            status_code=400,
            detail=f"无效的用例ID: {desc}。系统内置用例: {valid_ids}"
        )

    # 查套名（若未传则通过 suite_id 查）
    suite_name = body.suite_name
    suite_pkg_links = {}
    if body.suite_id:
        from app.models import TestSuite
        ts = (await db.execute(
            select(TestSuite).where(TestSuite.id == body.suite_id, TestSuite.is_deleted == False)
        )).scalar_one_or_none()
        if ts:
            if not suite_name:
                suite_name = ts.name
            suite_pkg_links = ts.pkg_links or {}

    # pkg_links：以测试套为基础，请求中传入的字段覆盖（支持只传 stability_duration_min 等单字段覆盖）
    if body.pkg_links:
        final_pkg_links = {**suite_pkg_links, **body.pkg_links}
    else:
        final_pkg_links = suite_pkg_links

    run_token = uuid4().hex
    task = CertTask(

        machine_id=machine.id,
        machine_ip=machine.ip,
        machine_name=machine.name,
        machine_cpu=getattr(machine, "cpu_model", None),
        machine_os=getattr(machine, "os_type", None),
        machine_kernel=getattr(machine, "kernel_version", None),
        machine_gpu=getattr(machine, "gpu_model", None),
        operator=body.operator or current_user.username,
        suite_id=body.suite_id,
        suite_name=suite_name,
        selected_cases=normalized_cases,
        pkg_links=final_pkg_links,
        status="pending",
        total_cases=len(normalized_cases),
        run_token=run_token,
    )

    db.add(task)
    await db.commit()
    await db.refresh(task)

    # 初始化每个用例的结果记录
    for idx, case_id in enumerate(normalized_cases):
        # 优先从数据库测例取名称，其次从引擎内置取
        if case_id in db_tc_map:
            case_name = db_tc_map[case_id].name
        elif case_id in ALL_CASES_MAP:
            case_name = ALL_CASES_MAP[case_id]["name"]
        else:
            case_name = case_id
        cr = CertCaseResult(
            task_id=task.id,
            case_id=case_id,
            case_name=case_name,
            status="pending",
            sort_order=idx,
        )
        db.add(cr)
    await db.commit()

    # 后台异步执行
    background_tasks.add_task(_run_task_bg, task.id, run_token)

    # 写入操作日志

    await _write_cert_audit(
        db, current_user.username, "cert_create",
        ip=machine.ip, name=machine.name,
        detail=f"新建认证任务#{task.id}，机器：{machine.name}（{machine.ip}），用例：{len(body.selected_cases)}个"
    )
    return CertTaskOut.model_validate(task)


# ── 后台任务执行器 ─────────────────────────────────────────────────────────
async def _run_task_bg(task_id: int, run_token: str):
    """后台异步执行认证任务（run_token 绑定，避免旧协程串扰回写）。"""
    HEARTBEAT_INTERVAL_SEC = 10
    heartbeat_stop = asyncio.Event()
    heartbeat_worker = None

    async def _get_active_task(db: AsyncSession):
        res = await db.execute(
            select(CertTask).where(
                CertTask.id == task_id,
                CertTask.run_token == run_token,
                CertTask.is_deleted == False,
            )
        )
        return res.scalar_one_or_none()

    async def _heartbeat_loop():
        while not heartbeat_stop.is_set():
            try:
                async with AsyncSessionLocal() as hb_db:
                    hb_task = await _get_active_task(hb_db)
                    if not hb_task or hb_task.status != "running":
                        return
                    hb_task.updated_at = datetime.utcnow()
                    await hb_db.commit()
            except Exception as e:
                logger.debug(f"[任务{task_id}] 心跳刷新失败: {e}")
            try:
                await asyncio.wait_for(heartbeat_stop.wait(), timeout=HEARTBEAT_INTERVAL_SEC)
            except asyncio.TimeoutError:
                pass

    try:
        async with AsyncSessionLocal() as db:
            task = await _get_active_task(db)
            if not task or task.status == "cancelled":
                return

            # 获取机器信息
            res2 = await db.execute(select(Machine).where(Machine.id == task.machine_id))
            machine = res2.scalar_one_or_none()
            if not machine:
                task.status = "failed"
                task.finished_at = datetime.utcnow()
                await db.commit()
                return

            password = decrypt_password(machine.password_enc)
            selected = list(task.selected_cases or [])
            pkg_links = task.pkg_links or {}

            task.status = "running"
            if not task.started_at:
                task.started_at = datetime.utcnow()
            task.updated_at = datetime.utcnow()
            await db.commit()

        # 防卡死心跳：任务运行期间定时刷新 updated_at
        heartbeat_worker = asyncio.create_task(_heartbeat_loop())

        passed = 0
        failed = 0
        skipped = 0

        for idx, case_id in enumerate(selected):
            async with AsyncSessionLocal() as db:
                task = await _get_active_task(db)
                if not task or task.status == "cancelled":
                    break

                task.current_case = case_id
                task.progress = int(idx / len(selected) * 100) if selected else 0
                task.updated_at = datetime.utcnow()
                await db.commit()

                # 更新用例为running
                res2 = await db.execute(
                    select(CertCaseResult).where(
                        CertCaseResult.task_id == task_id,
                        CertCaseResult.case_id == case_id
                    )
                )
                cr_row = res2.scalar_one_or_none()
                if cr_row and cr_row.status != "cancelled":
                    cr_row.status = "running"
                    cr_row.started_at = datetime.utcnow()
                    await db.commit()

            # 从数据库读取当前测例的完整配置（commands + assertions + variables + exec_mode + category）
            import json
            case_assertions = []
            case_commands = None   # None 表示使用引擎内置逻辑
            case_variables = []    # 测例变量列表，用于 {{varname}} 渲染
            case_exec_mode = "shell"
            case_nl_pre = ""
            case_nl_steps = ""
            case_nl_expected = ""
            case_name_db = None
            case_category = None   # 测例分类（数据库），优先级高于内置 ALL_CASES_MAP
            async with AsyncSessionLocal() as db2:
                # 精确匹配 case_id
                tc_res = await db2.execute(
                    select(TestCase).where(
                        TestCase.case_id == case_id,
                        TestCase.is_deleted == False
                    )
                )
                tc_row = tc_res.scalar_one_or_none()
                if tc_row:
                    case_name_db = tc_row.name
                    case_exec_mode = tc_row.exec_mode or "shell"
                    case_nl_pre = tc_row.nl_preconditions or ""
                    case_nl_steps = tc_row.nl_steps or ""
                    case_nl_expected = tc_row.nl_expected or ""
                    case_category = tc_row.category or None  # 数据库中配置的分类
                    if tc_row.assertions:
                        try:
                            case_assertions = json.loads(tc_row.assertions)
                        except Exception:
                            case_assertions = []
                    if tc_row.commands:
                        try:
                            case_commands = json.loads(tc_row.commands)
                        except Exception:
                            case_commands = None
                    if tc_row.variables:
                        try:
                            case_variables = json.loads(tc_row.variables)
                        except Exception:
                            case_variables = []

            # 若数据库未配置 category，从内置 ALL_CASES_MAP 中读取
            if not case_category and case_id in ALL_CASES_MAP:
                case_category = ALL_CASES_MAP[case_id].get("category")

            # 执行用例：根据 exec_mode 选择执行路径
            logger.info(f"[任务{task_id}] 执行 {case_id} (exec_mode={case_exec_mode}, "
                        f"category={case_category}, 自定义={case_id not in ALL_CASES_MAP})...")

            # AI 判题模式已屏蔽，统一走 shell 模式
            if False and case_exec_mode == "ai_judge":
                pass  # AI judge mode disabled
            else:
                # shell 模式
                case_result = await run_single_case(
                    ip=machine.ip,
                    username=machine.username,
                    password=password,
                    case_id=case_id,
                    pkg_links=pkg_links,
                    assertions=case_assertions,
                    db_commands=case_commands,   # 自定义命令列表
                    db_variables=case_variables, # 测例变量，用于 {{varname}} 渲染
                    category=case_category,      # 测例分类，稳定性→走长稳逻辑
                    task_id=task_id,             # 传入任务ID，供长稳监控检查取消信号
                    run_token=run_token,
                )

            # 保存结果：若测例已被取消（cancel接口提前写入），则不覆盖状态/结果，但合并引擎执行日志
            async with AsyncSessionLocal() as db:
                task = await _get_active_task(db)
                if not task:
                    break

                res2 = await db.execute(
                    select(CertCaseResult).where(
                        CertCaseResult.task_id == task_id,
                        CertCaseResult.case_id == case_id
                    )
                )
                cr_row = res2.scalar_one_or_none()
                if cr_row:
                    already_cancelled = cr_row.status == "cancelled"
                    if already_cancelled:
                        # 测例已被cancel接口提前标记：
                        # - 优先使用引擎返回的完整日志（case_result.raw_output）
                        # - 若引擎日志为空，保留db/文件中已有的日志不变
                        # - 追加 cancel 提示（若尚未包含）
                        CANCEL_HINT = "[任务已被手动取消，测例执行中止]"
                        engine_log = case_result.raw_output or ""
                        if engine_log:
                            # 引擎有完整日志：写文件覆盖（清理分片文件），确保完整
                            # 先清理已有分片文件，再写完整日志
                            import glob as _glob
                            safe_c = case_id.replace("/", "_").replace("\\", "_")
                            task_d = os.path.join(RAW_OUTPUT_DIR, str(task_id))
                            for _pf in _glob.glob(os.path.join(task_d, f"{safe_c}.part*.log")):
                                try:
                                    os.remove(_pf)
                                except Exception:
                                    pass
                            final_log = engine_log if CANCEL_HINT in engine_log else engine_log + "\n\n" + CANCEL_HINT
                            rel_path = _write_raw_output(task_id, case_id, final_log)
                            cr_row.raw_output = None
                            cr_row.raw_output_path = rel_path
                        # else: 引擎日志为空，db/文件中已有内容保留不动
                    else:
                        cr_row.status = case_result.status
                        cr_row.result = case_result.result
                        cr_row.detail = case_result.detail
                        # raw_output 写文件
                        if case_result.raw_output:
                            rel_path = _write_raw_output(task_id, case_id, case_result.raw_output)
                            cr_row.raw_output = None
                            cr_row.raw_output_path = rel_path
                        else:
                            cr_row.raw_output = None
                            cr_row.raw_output_path = None
                        cr_row.metrics = case_result.metrics
                        cr_row.error_msg = case_result.error_msg
                        cr_row.duration = case_result.duration
                        cr_row.finished_at = datetime.utcnow()
                    task.updated_at = datetime.utcnow()
                    await db.commit()

            if case_result.result == "Pass":
                passed += 1
            elif case_result.result == "Fail":
                failed += 1
            else:
                skipped += 1

            logger.info(f"[任务{task_id}] {case_id} -> {case_result.result}")

        # 生成报告并收口任务状态
        async with AsyncSessionLocal() as db:
            task = await _get_active_task(db)
            if not task:
                return

            res_cases = await db.execute(
                select(CertCaseResult).where(CertCaseResult.task_id == task_id)
            )
            all_results = res_cases.scalars().all()

            case_data = [
                {
                    "case_id": c.case_id,
                    "case_name": c.case_name,
                    "result": c.result or "",
                    "detail": c.detail or "",
                    "raw_output": _read_raw_output_sync(c),
                    "metrics": c.metrics or {},
                    "error_msg": c.error_msg or "",
                    "duration": c.duration or 0,
                }
                for c in sorted(all_results, key=lambda x: (x.sort_order if x.sort_order is not None else 9999, x.case_id))
            ]

            now = datetime.utcnow()
            report_html = generate_report_html(
                task_id=task_id,
                machine_name=task.machine_name,
                machine_ip=task.machine_ip,
                operator=task.operator,
                started_at=task.started_at,
                finished_at=now,
                case_results=case_data,
                pkg_links=task.pkg_links,
            )

            task.passed_cases = passed
            task.failed_cases = failed
            task.skipped_cases = skipped
            task.current_case = None
            task.updated_at = now
            task.report_html = report_html
            task.report_path = _write_report_file(task.id, task.machine_name, report_html)


            if task.status == "cancelled":
                task.progress = min(task.progress or 0, 99)
                if not task.finished_at:
                    task.finished_at = now
                await db.commit()
                logger.info(f"[任务{task_id}] 已取消收口，Pass={passed}, Fail={failed}, Skip={skipped}")
                return

            task.status = "completed"
            task.progress = 100
            task.finished_at = now
            await db.commit()
            logger.info(f"[任务{task_id}] 完成，Pass={passed}, Fail={failed}, Skip={skipped}")
    except Exception as e:
        logger.exception(f"[任务{task_id}] 后台执行异常，任务将置为 failed: {e}")
        try:
            async with AsyncSessionLocal() as db:
                task = await _get_active_task(db)
                if task and task.status in ("pending", "running"):
                    now = datetime.utcnow()
                    task.status = "failed"
                    task.current_case = None
                    task.finished_at = now
                    task.updated_at = now

                    running_rows = (await db.execute(
                        select(CertCaseResult).where(
                            CertCaseResult.task_id == task_id,
                            CertCaseResult.status == "running"
                        )
                    )).scalars().all()
                    err_msg = f"任务执行异常: {str(e)[:180]}"
                    for cr in running_rows:
                        cr.status = "fail"
                        cr.result = "Fail"
                        cr.error_msg = err_msg
                        cr.finished_at = now

                    await db.commit()
        except Exception as mark_err:
            logger.error(f"[任务{task_id}] 异常收口失败: {mark_err}")
    finally:
        heartbeat_stop.set()
        if heartbeat_worker:
            try:
                await asyncio.wait_for(heartbeat_worker, timeout=2)
            except Exception:
                heartbeat_worker.cancel()




# ── 获取任务列表 ───────────────────────────────────────────────────────────
@router.get("/tasks")
async def list_cert_tasks(
    machine_id: Optional[int] = None,
    status: Optional[str] = None,
    page: int = 1,
    page_size: int = 20,
    db: AsyncSession = Depends(get_db),
    current_user: SystemUser = Depends(get_current_user),
):
    from sqlalchemy import func, desc
    query = select(CertTask).where(CertTask.is_deleted == False)
    if machine_id:
        query = query.where(CertTask.machine_id == machine_id)
    if status:
        query = query.where(CertTask.status == status)

    count_q = select(func.count()).select_from(query.subquery())
    total = (await db.execute(count_q)).scalar()

    # 全局统计（不受分页/过滤影响，始终基于全量未删除任务）
    base_q = select(CertTask).where(CertTask.is_deleted == False)
    total_running = (await db.execute(
        select(func.count()).select_from(
            base_q.where(CertTask.status == "running").subquery()
        )
    )).scalar()
    total_passed = (await db.execute(
        select(func.count()).select_from(
            base_q.where(
                CertTask.status == "completed",
                CertTask.failed_cases == 0,
                CertTask.passed_cases > 0,
            ).subquery()
        )
    )).scalar()

    query = query.order_by(desc(CertTask.id)).offset((page - 1) * page_size).limit(page_size)
    tasks = (await db.execute(query)).scalars().all()

    return {
        "code": 0,
        "data": {
            "total": total,
            "total_running": total_running,
            "total_passed": total_passed,
            "page": page,
            "page_size": page_size,
            "items": [CertTaskOut.model_validate(t) for t in tasks],
        }
    }


# ── 获取单个任务详情 ───────────────────────────────────────────────────────
@router.get("/tasks/{task_id}")
async def get_cert_task(
    task_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: SystemUser = Depends(get_current_user),
):
    res = await db.execute(
        select(CertTask).where(CertTask.id == task_id, CertTask.is_deleted == False)
    )
    task = res.scalar_one_or_none()
    if not task:
        raise HTTPException(status_code=404, detail="任务不存在")

    res2 = await db.execute(
        select(CertCaseResult).where(CertCaseResult.task_id == task_id)
    )
    case_results = res2.scalars().all()

    # 预查数据库中测例的 category（用于自定义测例识别稳定性）
    case_ids = [c.case_id for c in case_results]
    db_tc_res = await db.execute(
        select(TestCase.case_id, TestCase.category).where(
            TestCase.case_id.in_(case_ids), TestCase.is_deleted == False
        )
    )
    db_category_map = {row[0]: row[1] for row in db_tc_res.all()}

    # raw_output 超过阈值时截断，只保留最后 2000 字符用于预览，避免大 JSON 传输卡顿
    RAW_OUTPUT_PREVIEW_LIMIT = 2000

    async def _case_result_dict(c: CertCaseResult) -> dict:
        d = CertCaseResultOut.model_validate(c).model_dump()
        raw = await _read_raw_output(c)
        d["raw_output_size"] = len(raw)
        if len(raw) > RAW_OUTPUT_PREVIEW_LIMIT:
            # 执行中的测例（running）：传递最后 2000 字，供前端实时展示步骤日志
            if c.status == "running":
                d["raw_output"] = raw[-RAW_OUTPUT_PREVIEW_LIMIT:]
            else:
                d["raw_output"] = None  # 超限时不传递，前端通过专用接口分页加载
        else:
            d["raw_output"] = raw if raw else None
        # 注入 category 字段：数据库优先，其次 ALL_CASES_MAP，前端用于识别稳定性测例
        d["category"] = (
            db_category_map.get(c.case_id)
            or ALL_CASES_MAP.get(c.case_id, {}).get("category")
        )
        return d

    sorted_results = sorted(case_results, key=lambda x: (x.sort_order if x.sort_order is not None else 9999, x.case_id))
    case_result_dicts = await asyncio.gather(*[_case_result_dict(c) for c in sorted_results])

    return {
        "code": 0,
        "data": {
            **CertTaskOut.model_validate(task).model_dump(),
            "case_results": list(case_result_dicts),
        }
    }


# ── 分页获取用例日志（大日志专用，按行分页）─────────────────────────────────
@router.get("/case-result/{result_id}/log")
async def get_case_result_log(
    result_id: int,
    offset: int = 0,       # 从第几行开始（0-based）
    limit: int = 200,      # 每次最多返回行数
    db: AsyncSession = Depends(get_db),
    current_user: SystemUser = Depends(get_current_user),
):
    """分页拉取用例原始日志，默认每次 200 行，支持从末尾反向加载"""
    res = await db.execute(
        select(CertCaseResult).where(CertCaseResult.id == result_id)
    )
    cr = res.scalar_one_or_none()
    if cr is None:
        raise HTTPException(status_code=404, detail="结果不存在")

    raw = await _read_raw_output(cr)
    lines = raw.splitlines()
    total_lines = len(lines)
    total_bytes = len(raw.encode("utf-8"))

    # offset < 0 表示从末尾倒数
    if offset < 0:
        start = max(0, total_lines + offset)
    else:
        start = min(offset, total_lines)
    end = min(start + limit, total_lines)

    return {
        "code": 0,
        "data": {
            "result_id": result_id,
            "total_lines": total_lines,
            "total_bytes": total_bytes,
            "offset": start,
            "limit": limit,
            "lines": lines[start:end],
            "has_more_before": start > 0,
            "has_more_after": end < total_lines,
        }
    }


# ── 取消任务 ───────────────────────────────────────────────────────────────
@router.post("/tasks/{task_id}/cancel")
async def cancel_cert_task(
    task_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: SystemUser = Depends(get_current_user),
):
    res = await db.execute(
        select(CertTask).where(CertTask.id == task_id, CertTask.is_deleted == False)
    )
    task = res.scalar_one_or_none()
    if not task:
        raise HTTPException(status_code=404, detail="任务不存在")
    if task.status not in ("pending", "running"):
        raise HTTPException(status_code=400, detail="只能取消进行中的任务")
    task.status = "cancelled"
    task.finished_at = datetime.utcnow()
    await db.commit()

    # 将所有仍为 running 状态的测例结果标记为 cancelled（保留已有执行日志）
    async with AsyncSessionLocal() as db2:
        running_res = await db2.execute(
            select(CertCaseResult).where(
                CertCaseResult.task_id == task_id,
                CertCaseResult.status == "running"
            )
        )
        for cr in running_res.scalars().all():
            cr.status = "cancelled"
            cr.result = "cancelled"
            # 追加取消提示到日志文件；若已有文件路径则追加到文件，否则写 db 字段
            CANCEL_HINT_MSG = "\n\n[任务已被手动取消，测例执行中止]"
            if cr.raw_output_path:
                # 已有日志文件（长稳分片模式），追加到文件
                try:
                    _append_live_log(task_id, cr.case_id, CANCEL_HINT_MSG)
                except Exception:
                    pass
            elif cr.raw_output:
                cr.raw_output = cr.raw_output + CANCEL_HINT_MSG
            else:
                cr.raw_output = "[任务已被手动取消，测例执行中止]"
        await db2.commit()

    # 写入操作日志
    await _write_cert_audit(
        db, current_user.username, "cert_cancel",
        ip=task.machine_ip, name=task.machine_name,
        detail=f"取消认证任务#{task_id}，机器：{task.machine_name}（{task.machine_ip}）"
    )
    return {"code": 0, "message": "任务已取消"}


# ── 查看HTML报告（支持 ?token= 直接访问，用于 window.open）─────────────────
_opt_bearer = HTTPBearer(auto_error=False)


@router.get("/tasks/{task_id}/report", response_class=HTMLResponse)
async def get_cert_report(
    task_id: int,
    token: Optional[str] = None,   # query 参数方式传 token
    download: Optional[int] = None, # download=1 时以附件方式下载
    credentials = Depends(_opt_bearer),
    db: AsyncSession = Depends(get_db),
):
    # 优先 query token，其次 Authorization header
    raw_token = token or (credentials.credentials if credentials else None)
    if not raw_token:
        raise HTTPException(status_code=401, detail="未提供认证Token")
    payload = decode_token(raw_token)
    if not payload:
        raise HTTPException(status_code=401, detail="Token无效或已过期")
    res = await db.execute(
        select(CertTask).where(CertTask.id == task_id, CertTask.is_deleted == False)
    )
    task = res.scalar_one_or_none()
    if not task:
        raise HTTPException(status_code=404, detail="任务不存在")

    # 优先使用文件路径报告，其次数据库缓存报告；都不存在时实时重建并回写路径
    html = _read_report_file(task.report_path)
    if not html:
        html = task.report_html

    # 首次缺失或命中历史模板时，重建并回写报告（芯片型号与北京时间统一修正）
    if not html or _report_needs_rebuild(html):
        html = await _build_report_html_for_task(db, task)

    # 兼容旧报告文案（兜底纯文本替换）
    normalized_html = _normalize_report_html(html)
    if normalized_html != html:
        html = normalized_html

    # 回写文件与数据库缓存，确保页面和下载都使用最新报告
    task.report_path = _write_report_file(task.id, task.machine_name, html)
    if task.finished_at and task.finished_at <= datetime.utcnow() - timedelta(days=REPORT_DB_RETENTION_DAYS):
        task.report_html = None
    else:
        task.report_html = html
    task.updated_at = datetime.utcnow()
    await db.commit()

    if download:
        import urllib.parse
        safe_name = f"cert_report_task{task_id}_{task.machine_name}.html"
        # RFC 5987 编码，兼容中文/特殊字符文件名
        encoded_name = urllib.parse.quote(safe_name, safe="")
        ascii_name = safe_name.encode("ascii", "replace").decode("ascii").replace("?", "_")
        cd = f"attachment; filename=\"{ascii_name}\"; filename*=UTF-8''{encoded_name}"
        return Response(
            content=html.encode("utf-8"),
            media_type="text/html; charset=utf-8",
            headers={"Content-Disposition": cd},
        )
    return HTMLResponse(content=html)


# ── 删除任务 ───────────────────────────────────────────────────────────────
@router.delete("/tasks/{task_id}")
async def delete_cert_task(
    task_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: SystemUser = Depends(get_current_user),
):
    res = await db.execute(
        select(CertTask).where(CertTask.id == task_id, CertTask.is_deleted == False)
    )
    task = res.scalar_one_or_none()
    if not task:
        raise HTTPException(status_code=404, detail="任务不存在")
    if task.status == "running":
        raise HTTPException(status_code=400, detail="任务正在执行中，禁止删除；请先取消并等待任务结束")

    # 保存日志所需字段（物理删除后 task 对象将失效）

    _machine_ip   = task.machine_ip
    _machine_name = task.machine_name
    _report_path = task.report_path


    # 写入操作日志（在删除前执行，确保日志可写入）
    await _write_cert_audit(
        db, current_user.username, "cert_delete",
        ip=_machine_ip, name=_machine_name,
        detail=f"删除认证任务#{task_id}，机器：{_machine_name}（{_machine_ip}）"
    )

    # 物理删除：先删子表 cert_case_result，再删主表 cert_task
    from sqlalchemy import delete as sql_delete
    await db.execute(sql_delete(CertCaseResult).where(CertCaseResult.task_id == task_id))
    await db.execute(sql_delete(CertTask).where(CertTask.id == task_id))
    await db.commit()

    # 删除磁盘上的 raw_output 文件目录 + 报告文件
    _delete_task_files(task_id)
    _delete_report_file(_report_path)

    # 每隔一定次数自动执行 VACUUM 回收 SQLite 空间（异步后台执行，不阻塞响应）

    import asyncio as _asyncio
    _asyncio.get_event_loop().run_in_executor(None, _try_vacuum_db)

    return {"code": 0, "message": "删除成功"}


# ── 重新执行任务 ────────────────────────────────────────────────────────────
@router.post("/tasks/{task_id}/retry", response_model=CertTaskOut)
async def retry_cert_task(
    task_id: int,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
    current_user: SystemUser = Depends(get_current_user),
):
    """重置任务状态并重新执行（复用原任务记录）"""
    res = await db.execute(
        select(CertTask).where(CertTask.id == task_id, CertTask.is_deleted == False)
    )
    task = res.scalar_one_or_none()
    if not task:
        raise HTTPException(status_code=404, detail="任务不存在")
    if task.status in ("pending", "running"):
        raise HTTPException(status_code=400, detail="任务正在执行中，无法重新执行")

    # 重置任务状态
    _delete_report_file(task.report_path)
    run_token = uuid4().hex
    task.status = "pending"
    task.run_token = run_token
    task.passed_cases = 0

    task.failed_cases = 0

    task.skipped_cases = 0
    task.current_case = None
    task.progress = 0
    task.started_at = None
    task.finished_at = None
    task.report_html = None
    task.report_path = None
    await db.commit()


    # 重置所有用例结果为 pending，清理旧日志文件
    res2 = await db.execute(
        select(CertCaseResult).where(CertCaseResult.task_id == task_id)
    )
    old_results = res2.scalars().all()
    for cr in old_results:
        cr.status = "pending"
        cr.result = None
        cr.detail = None
        cr.raw_output = None
        cr.raw_output_path = None
        cr.metrics = None
        cr.error_msg = None
        cr.duration = None
        cr.started_at = None
        cr.finished_at = None
    await db.commit()
    # 删除磁盘上旧的 raw_output 文件
    _delete_task_files(task_id)
    await db.refresh(task)

    # 后台异步执行
    background_tasks.add_task(_run_task_bg, task.id, run_token)

    await _write_cert_audit(

        db, current_user.username, "cert_retry",
        ip=task.machine_ip, name=task.machine_name,
        detail=f"重新执行认证任务#{task_id}，机器：{task.machine_name}（{task.machine_ip}）"
    )
    return CertTaskOut.model_validate(task)


# ── 复制任务 ───────────────────────────────────────────────────────────────
@router.post("/tasks/{task_id}/clone", response_model=CertTaskOut)
async def clone_cert_task(
    task_id: int,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
    current_user: SystemUser = Depends(get_current_user),
):
    """以原任务配置为模板，创建一个新的认证任务并立即执行"""
    res = await db.execute(
        select(CertTask).where(CertTask.id == task_id, CertTask.is_deleted == False)
    )
    src = res.scalar_one_or_none()
    if not src:
        raise HTTPException(status_code=404, detail="任务不存在")

    # 验证机器仍存在
    res2 = await db.execute(
        select(Machine).where(Machine.id == src.machine_id, Machine.is_deleted == False)
    )
    machine = res2.scalar_one_or_none()
    if not machine:
        raise HTTPException(status_code=404, detail="原任务关联的机器已不存在，无法复制")

    run_token = uuid4().hex
    new_task = CertTask(
        machine_id=src.machine_id,

        machine_ip=src.machine_ip,
        machine_name=src.machine_name,
        machine_cpu=src.machine_cpu,
        machine_os=src.machine_os,
        machine_kernel=src.machine_kernel,
        machine_gpu=src.machine_gpu,
        operator=current_user.username,
        selected_cases=src.selected_cases,
        pkg_links=src.pkg_links or {},
        status="pending",
        total_cases=src.total_cases,
        run_token=run_token,
    )

    db.add(new_task)
    await db.commit()
    await db.refresh(new_task)

    # 初始化用例结果记录
    for idx, case_id in enumerate(src.selected_cases):
        case_info = ALL_CASES_MAP.get(case_id)
        if case_info:
            db.add(CertCaseResult(
                task_id=new_task.id,
                case_id=case_id,
                case_name=case_info["name"],
                status="pending",
                sort_order=idx,
            ))
    await db.commit()

    # 后台异步执行
    background_tasks.add_task(_run_task_bg, new_task.id, run_token)

    await _write_cert_audit(

        db, current_user.username, "cert_clone",
        ip=new_task.machine_ip, name=new_task.machine_name,
        detail=f"复制认证任务#{task_id}→#{new_task.id}，机器：{new_task.machine_name}（{new_task.machine_ip}）"
    )
    return CertTaskOut.model_validate(new_task)

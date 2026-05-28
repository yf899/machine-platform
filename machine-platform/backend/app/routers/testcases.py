"""
测例管理模块 API
提供 TestCase（测例）和 TestSuite（测试套）的 CRUD 接口
"""
import json
import logging
from datetime import datetime, timedelta
from typing import Optional, List

from fastapi import APIRouter, Depends, HTTPException, Query, Body
from pydantic import BaseModel, Field

from sqlalchemy import select, func, delete as sql_delete, and_, or_

from sqlalchemy.ext.asyncio import AsyncSession


from app.auth import get_current_user
from app.database import get_db, AsyncSessionLocal

from app.models import TestCase, TestSuite, SystemUser, AuditLog

router = APIRouter(prefix="/testcases", tags=["测例管理"])
logger = logging.getLogger(__name__)


# ── Pydantic Schemas ──────────────────────────────────────────────────────────

class TestCaseCreate(BaseModel):
    case_id: str
    name: str
    description: Optional[str] = None
    timeout_sec: int = 60
    retry_count: int = 0
    applicable_platforms: Optional[list] = None
    variables: Optional[list] = None
    commands: Optional[list] = None
    assertions: Optional[list] = None
    category: Optional[str] = None
    # AI 判题模式字段
    exec_mode: Optional[str] = "shell"       # shell / ai_judge
    nl_preconditions: Optional[str] = None   # 前置条件（自然语言）
    nl_steps: Optional[str] = None           # 操作步骤（自然语言）
    nl_expected: Optional[str] = None        # 预期结果（自然语言）


class TestCaseUpdate(BaseModel):
    name: Optional[str] = None
    description: Optional[str] = None
    timeout_sec: Optional[int] = None
    retry_count: Optional[int] = None
    applicable_platforms: Optional[list] = None
    variables: Optional[list] = None
    commands: Optional[list] = None
    assertions: Optional[list] = None
    category: Optional[str] = None
    # AI 判题模式字段
    exec_mode: Optional[str] = None
    nl_preconditions: Optional[str] = None
    nl_steps: Optional[str] = None
    nl_expected: Optional[str] = None


class TestSuiteCreate(BaseModel):
    name: str
    description: Optional[str] = None
    platform_filters: Optional[list] = None
    global_variables: Optional[list] = None
    pkg_links: Optional[dict] = None
    case_ids: Optional[list] = None
    is_published: bool = False


class TestSuiteUpdate(BaseModel):
    name: Optional[str] = None
    description: Optional[str] = None
    platform_filters: Optional[list] = None
    global_variables: Optional[list] = None
    pkg_links: Optional[dict] = None
    case_ids: Optional[list] = None
    is_published: Optional[bool] = None


class TestcasesImportPayload(BaseModel):
    format: str = "testcases_bundle_v1"
    test_suites: list = Field(default_factory=list)
    test_cases: list = Field(default_factory=list)



def _tc_out(tc: TestCase) -> dict:

    return {
        "id": tc.id,
        "case_id": tc.case_id,
        "name": tc.name,
        "description": tc.description,
        "timeout_sec": tc.timeout_sec,
        "retry_count": tc.retry_count,
        "applicable_platforms": _json_load(tc.applicable_platforms, []),
        "variables": _json_load(tc.variables, []),
        "commands": _json_load(tc.commands, []),
        "assertions": _json_load(tc.assertions, []),
        "category": tc.category,
        "exec_mode": tc.exec_mode or "shell",
        "nl_preconditions": tc.nl_preconditions or "",
        "nl_steps": tc.nl_steps or "",
        "nl_expected": tc.nl_expected or "",
        "created_by": tc.created_by,
        "created_at": tc.created_at.isoformat() if tc.created_at else None,
        "updated_at": tc.updated_at.isoformat() if tc.updated_at else None,
        "deleted_at": tc.deleted_at.isoformat() if getattr(tc, "deleted_at", None) else None,
    }



def _ts_out(ts: TestSuite, cases: list = None) -> dict:
    return {
        "id": ts.id,
        "name": ts.name,
        "description": ts.description,
        "platform_filters": _json_load(ts.platform_filters, []),
        "global_variables": _json_load(ts.global_variables, []),
        "pkg_links": ts.pkg_links or {},
        "case_ids": _json_load(ts.case_ids, []),
        "is_published": ts.is_published,
        "created_by": ts.created_by,
        "created_at": ts.created_at.isoformat() if ts.created_at else None,
        "updated_at": ts.updated_at.isoformat() if ts.updated_at else None,
        "cases": cases or [],
    }


def _json_load(val, default):
    if val is None:
        return default
    if isinstance(val, (list, dict)):
        return val
    if isinstance(val, str) and val.strip() == "":
        return default
    try:
        return json.loads(val)
    except Exception:
        return default


def _json_dump(val) -> Optional[str]:
    if val is None:
        return None
    return json.dumps(val, ensure_ascii=False)


def _utcnow() -> datetime:
    return datetime.utcnow()


def _compute_purge_at(deleted_at: Optional[datetime]) -> Optional[datetime]:
    if not deleted_at:
        return None
    return deleted_at + timedelta(days=7)


def _case_recycle_meta(tc: TestCase) -> dict:
    deleted_at = getattr(tc, "deleted_at", None)
    purge_at = _compute_purge_at(deleted_at)
    days_left = None
    if purge_at:
        delta = purge_at - _utcnow()
        days_left = max(0, int(delta.total_seconds() // 86400) + (1 if delta.total_seconds() % 86400 else 0))
    return {
        "deleted_at": deleted_at.isoformat() if deleted_at else None,
        "purge_at": purge_at.isoformat() if purge_at else None,
        "days_left": days_left,
    }


async def _purge_expired_deleted_cases(db: AsyncSession) -> int:
    threshold = _utcnow() - timedelta(days=7)
    rows = (await db.execute(
        select(TestCase).where(
            TestCase.is_deleted == True,
            TestCase.deleted_at.is_not(None),
            TestCase.deleted_at <= threshold,
        )
    )).scalars().all()
    if not rows:
        return 0

    removed_case_ids = [r.case_id for r in rows]

    # 双保险：从测试套引用中剔除这些已过期测例
    suites = (await db.execute(select(TestSuite).where(TestSuite.is_deleted == False))).scalars().all()
    for suite in suites:
        ids = _json_load(suite.case_ids, [])
        new_ids = [x for x in ids if x not in removed_case_ids]
        if new_ids != ids:
            suite.case_ids = _json_dump(new_ids)
            suite.updated_at = _utcnow()

    await db.execute(
        sql_delete(TestCase).where(TestCase.id.in_([r.id for r in rows]))
    )
    await db.commit()
    return len(rows)


async def cleanup_expired_deleted_cases_job() -> int:
    async with AsyncSessionLocal() as db:
        return await _purge_expired_deleted_cases(db)


async def _write_audit(db: AsyncSession, operator: str, action: str,

                       target_name: str = None, detail: str = None,
                       module: str = None):
    """写入测例管理操作日志；module 填入 target_ip 字段作为操作对象模块名"""
    log = AuditLog(
        operator=operator, action=action,
        target_ip=module, target_name=target_name, detail=detail
    )
    db.add(log)
    # 不单独 commit，由调用方在业务 commit 中一并提交


# ── TestCase CRUD ─────────────────────────────────────────────────────────────

@router.get("/cases")
async def list_cases(
    search: str = Query("", description="搜索名称/ID"),
    category: str = Query("", description="分类过滤"),
    page: int = Query(1, ge=1),
    page_size: int = Query(100, ge=1, le=500),
    db: AsyncSession = Depends(get_db),
    _: SystemUser = Depends(get_current_user),
):
    q = select(TestCase).where(TestCase.is_deleted == False)
    if search:
        q = q.where(
            TestCase.name.contains(search) | TestCase.case_id.contains(search)
        )
    if category:
        q = q.where(TestCase.category == category)
    q = q.order_by(TestCase.case_id)

    total_res = await db.execute(select(func.count()).select_from(q.subquery()))
    total = total_res.scalar()

    q = q.offset((page - 1) * page_size).limit(page_size)
    rows = (await db.execute(q)).scalars().all()
    return {"total": total, "items": [_tc_out(r) for r in rows]}


@router.get("/cases/{case_id_or_id}")
async def get_case(
    case_id_or_id: str,
    db: AsyncSession = Depends(get_db),
    _: SystemUser = Depends(get_current_user),
):
    # 支持数字ID或字符串 case_id
    if case_id_or_id.isdigit():
        q = select(TestCase).where(TestCase.id == int(case_id_or_id), TestCase.is_deleted == False)
    else:
        q = select(TestCase).where(TestCase.case_id == case_id_or_id, TestCase.is_deleted == False)
    tc = (await db.execute(q)).scalar_one_or_none()
    if not tc:
        raise HTTPException(status_code=404, detail="测例不存在")
    return _tc_out(tc)


@router.post("/cases", status_code=201)
async def create_case(
    body: TestCaseCreate,
    db: AsyncSession = Depends(get_db),
    current_user: SystemUser = Depends(get_current_user),
):
    from sqlalchemy.exc import IntegrityError as SAIntegrityError
    # 检查 case_id 唯一（含软删除记录）
    exists = (await db.execute(
        select(TestCase).where(TestCase.case_id == body.case_id)
    )).scalar_one_or_none()
    if exists:
        if exists.is_deleted:
            raise HTTPException(
                status_code=400,
                detail=f"测例ID {body.case_id} 在回收站中，请先恢复或彻底删除后再新建"
            )
        raise HTTPException(status_code=400, detail=f"测例ID {body.case_id} 已存在")


    tc = TestCase(
        case_id=body.case_id,
        name=body.name,
        description=body.description,
        timeout_sec=body.timeout_sec,
        retry_count=body.retry_count,
        applicable_platforms=_json_dump(body.applicable_platforms),
        variables=_json_dump(body.variables),
        commands=_json_dump(body.commands),
        assertions=_json_dump(body.assertions),
        category=body.category,
        exec_mode=body.exec_mode or "shell",
        nl_preconditions=body.nl_preconditions,
        nl_steps=body.nl_steps,
        nl_expected=body.nl_expected,
        created_by=current_user.username,
    )
    db.add(tc)
    await _write_audit(db, current_user.username, "testcase_create",
                       target_name=body.case_id,
                       detail=f"新建测例: {body.case_id} {body.name}",
                       module="认证测例")
    try:
        await db.commit()
    except SAIntegrityError:
        await db.rollback()
        raise HTTPException(status_code=400, detail=f"测例ID {body.case_id} 已存在，请换一个ID")
    await db.refresh(tc)
    return _tc_out(tc)


@router.put("/cases/{case_id_or_id}")
async def update_case(
    case_id_or_id: str,
    body: TestCaseUpdate,
    db: AsyncSession = Depends(get_db),
    current_user: SystemUser = Depends(get_current_user),
):
    if case_id_or_id.isdigit():
        q = select(TestCase).where(TestCase.id == int(case_id_or_id), TestCase.is_deleted == False)
    else:
        q = select(TestCase).where(TestCase.case_id == case_id_or_id, TestCase.is_deleted == False)
    tc = (await db.execute(q)).scalar_one_or_none()
    if not tc:
        raise HTTPException(status_code=404, detail="测例不存在")

    update_data = body.model_dump(exclude_unset=True)
    json_fields = {"applicable_platforms", "variables", "commands", "assertions"}
    text_fields = {"nl_preconditions", "nl_steps", "nl_expected"}
    changed_fields = list(update_data.keys())
    for k, v in update_data.items():
        if k in json_fields:
            setattr(tc, k, _json_dump(v))
        elif k in text_fields:
            setattr(tc, k, v)  # 直接存 Text 字段
        else:
            setattr(tc, k, v)
    tc.updated_at = datetime.utcnow()
    await _write_audit(db, current_user.username, "testcase_update",
                       target_name=tc.case_id,
                       detail=f"更新测例: {tc.case_id} {tc.name}，变更字段: {', '.join(changed_fields)}",
                       module="认证测例")
    await db.commit()
    await db.refresh(tc)
    return _tc_out(tc)


@router.post("/cases/{case_id_or_id}/rename")
async def rename_case(
    case_id_or_id: str,
    body: dict,
    db: AsyncSession = Depends(get_db),
    current_user: SystemUser = Depends(get_current_user),
):
    """修改测例ID（case_id），同步更新所有测试套中的引用。
    body: { "new_case_id": "TC_XXX" }
    """
    new_case_id = (body.get("new_case_id") or "").strip()
    if not new_case_id:
        raise HTTPException(status_code=400, detail="新测例ID不能为空")

    # 查找目标测例
    if case_id_or_id.isdigit():
        q = select(TestCase).where(TestCase.id == int(case_id_or_id), TestCase.is_deleted == False)
    else:
        q = select(TestCase).where(TestCase.case_id == case_id_or_id, TestCase.is_deleted == False)
    tc = (await db.execute(q)).scalar_one_or_none()
    if not tc:
        raise HTTPException(status_code=404, detail="测例不存在")

    old_case_id = tc.case_id
    if old_case_id == new_case_id:
        return _tc_out(tc)  # 无变化

    # 检查新ID是否冲突
    conflict = (await db.execute(
        select(TestCase).where(TestCase.case_id == new_case_id)
    )).scalar_one_or_none()
    if conflict:
        if conflict.is_deleted:
            raise HTTPException(status_code=400, detail=f"测例ID {new_case_id} 在回收站中，请先恢复或彻底删除")
        raise HTTPException(status_code=400, detail=f"测例ID {new_case_id} 已存在，请换一个ID")


    # 更新测例ID
    tc.case_id = new_case_id
    tc.updated_at = datetime.utcnow()

    # 同步更新所有测试套中的 case_ids 引用
    suites_res = await db.execute(select(TestSuite).where(TestSuite.is_deleted == False))
    updated_suites = []
    for suite in suites_res.scalars().all():
        ids = _json_load(suite.case_ids, [])
        if old_case_id in ids:
            ids = [new_case_id if i == old_case_id else i for i in ids]
            suite.case_ids = _json_dump(ids)
            suite.updated_at = datetime.utcnow()
            updated_suites.append(suite.name)

    await _write_audit(db, current_user.username, "testcase_rename",
                       target_name=new_case_id,
                       detail=f"重命名测例ID: {old_case_id} → {new_case_id}，涉及测试套: {', '.join(updated_suites) or '无'}",
                       module="认证测例")
    await db.commit()
    await db.refresh(tc)
    return _tc_out(tc)


@router.delete("/cases/{case_id_or_id}", status_code=204)
async def delete_case(
    case_id_or_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: SystemUser = Depends(get_current_user),
):
    if case_id_or_id.isdigit():
        q = select(TestCase).where(TestCase.id == int(case_id_or_id), TestCase.is_deleted == False)
    else:
        q = select(TestCase).where(TestCase.case_id == case_id_or_id, TestCase.is_deleted == False)
    tc = (await db.execute(q)).scalar_one_or_none()
    if not tc:
        raise HTTPException(status_code=404, detail="测例不存在")
    tc.is_deleted = True
    tc.deleted_at = _utcnow()
    tc.updated_at = _utcnow()

    # 同步从所有测试套的 case_ids 中移除该测例（移除全部重复项）
    removed_case_id = tc.case_id
    suites_res = await db.execute(select(TestSuite).where(TestSuite.is_deleted == False))
    for suite in suites_res.scalars().all():
        ids = _json_load(suite.case_ids, [])
        new_ids = [x for x in ids if x != removed_case_id]
        if new_ids != ids:
            suite.case_ids = _json_dump(new_ids)
            suite.updated_at = _utcnow()


    await _write_audit(db, current_user.username, "testcase_delete",
                       target_name=tc.case_id,
                       detail=f"删除测例: {tc.case_id} {tc.name}",
                       module="认证测例")
    await db.commit()


# ── TestSuite CRUD ────────────────────────────────────────────────────────────





@router.get("/suites")
async def list_suites(

    search: str = Query("", description="搜索名称"),
    page: int = Query(1, ge=1),
    page_size: int = Query(100, ge=1, le=500),
    db: AsyncSession = Depends(get_db),
    _: SystemUser = Depends(get_current_user),
):
    q = select(TestSuite).where(TestSuite.is_deleted == False)
    if search:
        q = q.where(TestSuite.name.contains(search))
    q = q.order_by(TestSuite.id)

    total_res = await db.execute(select(func.count()).select_from(q.subquery()))
    total = total_res.scalar()

    q = q.offset((page - 1) * page_size).limit(page_size)
    rows = (await db.execute(q)).scalars().all()

    # 批量获取每个测试套关联的测例摘要
    result = []
    for ts in rows:
        case_ids = _json_load(ts.case_ids, [])
        cases_brief = []
        if case_ids:
            tc_rows = (await db.execute(
                select(TestCase).where(
                    TestCase.case_id.in_(case_ids),
                    TestCase.is_deleted == False
                )
            )).scalars().all()
            tc_map = {tc.case_id: tc for tc in tc_rows}
            cases_brief = [
                {"case_id": cid, "name": tc_map[cid].name if cid in tc_map else cid,
                 "category": tc_map[cid].category if cid in tc_map else None}
                for cid in case_ids
            ]
        result.append(_ts_out(ts, cases_brief))

    return {"total": total, "items": result}


@router.get("/suites/{suite_id}")
async def get_suite(
    suite_id: int,
    db: AsyncSession = Depends(get_db),
    _: SystemUser = Depends(get_current_user),
):
    ts = (await db.execute(
        select(TestSuite).where(TestSuite.id == suite_id, TestSuite.is_deleted == False)
    )).scalar_one_or_none()
    if not ts:
        raise HTTPException(status_code=404, detail="测试套不存在")

    case_ids = _json_load(ts.case_ids, [])
    cases_detail = []
    if case_ids:
        tc_rows = (await db.execute(
            select(TestCase).where(
                TestCase.case_id.in_(case_ids),
                TestCase.is_deleted == False
            )
        )).scalars().all()
        tc_map = {tc.case_id: tc for tc in tc_rows}
        cases_detail = [_tc_out(tc_map[cid]) for cid in case_ids if cid in tc_map]

    return _ts_out(ts, cases_detail)


@router.post("/suites", status_code=201)
async def create_suite(
    body: TestSuiteCreate,
    db: AsyncSession = Depends(get_db),
    current_user: SystemUser = Depends(get_current_user),
):
    ts = TestSuite(
        name=body.name,
        description=body.description,
        platform_filters=_json_dump(body.platform_filters),
        global_variables=_json_dump(body.global_variables),
        pkg_links=body.pkg_links or {},
        case_ids=_json_dump(body.case_ids or []),
        is_published=body.is_published,
        created_by=current_user.username,
    )
    db.add(ts)
    await _write_audit(db, current_user.username, "testsuite_create",
                       target_name=body.name,
                       detail=f"新建测试套: {body.name}",
                       module="认证测试套")
    await db.commit()
    await db.refresh(ts)
    return _ts_out(ts)


@router.put("/suites/{suite_id}")
async def update_suite(
    suite_id: int,
    body: TestSuiteUpdate,
    db: AsyncSession = Depends(get_db),
    current_user: SystemUser = Depends(get_current_user),
):
    ts = (await db.execute(
        select(TestSuite).where(TestSuite.id == suite_id, TestSuite.is_deleted == False)
    )).scalar_one_or_none()
    if not ts:
        raise HTTPException(status_code=404, detail="测试套不存在")

    update_data = body.model_dump(exclude_unset=True)
    json_fields = {"platform_filters", "global_variables", "case_ids"}
    changed_fields = list(update_data.keys())
    for k, v in update_data.items():
        if k in json_fields:
            setattr(ts, k, _json_dump(v))
        elif k == "pkg_links":
            ts.pkg_links = v or {}
        else:
            setattr(ts, k, v)
    ts.updated_at = datetime.utcnow()
    await _write_audit(db, current_user.username, "testsuite_update",
                       target_name=ts.name,
                       detail=f"更新测试套: {ts.name}，变更字段: {', '.join(changed_fields)}",
                       module="认证测试套")
    await db.commit()
    await db.refresh(ts)
    return _ts_out(ts)


@router.post("/suites/{suite_id}/clone", status_code=201)
async def clone_suite(
    suite_id: int,
    body: dict,
    db: AsyncSession = Depends(get_db),
    current_user: SystemUser = Depends(get_current_user),
):
    """复制测试套（只复制配置，不复制测例）。
    body: { "name": "新套名称（必填）", "description": "可选描述" }
    """
    ts = (await db.execute(
        select(TestSuite).where(TestSuite.id == suite_id, TestSuite.is_deleted == False)
    )).scalar_one_or_none()
    if not ts:
        raise HTTPException(status_code=404, detail="测试套不存在")

    new_name = (body.get("name") or "").strip()
    if not new_name:
        raise HTTPException(status_code=400, detail="新测试套名称不能为空")

    new_suite = TestSuite(
        name=new_name,
        description=body.get("description", ts.description) or "",
        platform_filters=ts.platform_filters,
        global_variables=ts.global_variables,
        pkg_links=ts.pkg_links or {},
        case_ids=_json_dump([]),          # 不复制测例，空列表
        is_published=False,               # 复制品默认为草稿
        created_by=current_user.username,
    )
    db.add(new_suite)
    await _write_audit(db, current_user.username, "testsuite_create",
                       target_name=new_name,
                       detail=f"复制测试套 '{ts.name}' → '{new_name}'（仅配置，不含测例）",
                       module="认证测试套")
    await db.commit()
    await db.refresh(new_suite)
    return _ts_out(new_suite)


@router.post("/suites/{suite_id}/clone-cases", status_code=201)
async def clone_cases_to_suite(
    suite_id: int,
    body: dict,
    db: AsyncSession = Depends(get_db),
    current_user: SystemUser = Depends(get_current_user),
):
    """
    将选定测例复制（克隆）到指定测试套，测例ID自动拼接为 {套名前缀}-{原ID}。
    body: { "source_case_ids": ["TC001", ...] }
    返回: 新创建的测例列表 + 更新后测试套 case_ids
    """
    ts = (await db.execute(
        select(TestSuite).where(TestSuite.id == suite_id, TestSuite.is_deleted == False)
    )).scalar_one_or_none()
    if not ts:
        raise HTTPException(status_code=404, detail="测试套不存在")

    source_ids = body.get("source_case_ids", [])
    if not source_ids:
        raise HTTPException(status_code=400, detail="请指定要复制的测例")

    # 生成套前缀：取套名首个词（字母+数字）或 id
    import re as _re
    suite_prefix = _re.sub(r'[^\w]', '', ts.name)[:8] or f"S{ts.id}"

    # 查出源测例
    src_rows = (await db.execute(
        select(TestCase).where(
            TestCase.case_id.in_(source_ids),
            TestCase.is_deleted == False
        )
    )).scalars().all()
    src_map = {tc.case_id: tc for tc in src_rows}

    current_ids = _json_load(ts.case_ids, [])
    new_ids = []

    for src_id in source_ids:
        src = src_map.get(src_id)
        if not src:
            continue

        # 新测例ID = {前缀}-{源ID}，若冲突则自动追加 -2 / -3 ...，确保每次复制都是独立测例
        base_case_id = f"{suite_prefix}-{src_id}"
        new_case_id = base_case_id
        suffix = 1
        while True:
            existing_any = (await db.execute(
                select(TestCase).where(TestCase.case_id == new_case_id)
            )).scalar_one_or_none()
            if existing_any is None:
                break
            suffix += 1
            new_case_id = f"{base_case_id}-{suffix}"

        cloned = TestCase(
            case_id=new_case_id,
            name=src.name,
            description=src.description,
            timeout_sec=src.timeout_sec,
            retry_count=src.retry_count,
            applicable_platforms=src.applicable_platforms,
            variables=src.variables,
            commands=src.commands,
            assertions=src.assertions,
            category=src.category,
            exec_mode=src.exec_mode,
            nl_preconditions=src.nl_preconditions,
            nl_steps=src.nl_steps,
            nl_expected=src.nl_expected,
            created_by=current_user.username,
        )
        db.add(cloned)
        new_ids.append(new_case_id)


    # 更新测试套的 case_ids
    merged_ids = current_ids + [i for i in new_ids if i not in current_ids]
    ts.case_ids = _json_dump(merged_ids)
    ts.updated_at = datetime.utcnow()
    await _write_audit(db, current_user.username, "testsuite_clone_cases",
                       target_name=ts.name,
                       detail=f"复制测例到测试套: {ts.name}，新增: {', '.join(new_ids)}",
                       module="认证测试套")
    await db.commit()
    await db.refresh(ts)

    return {"suite_id": suite_id, "added_case_ids": new_ids, "case_ids": merged_ids}


@router.delete("/suites/{suite_id}", status_code=204)
async def delete_suite(
    suite_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: SystemUser = Depends(get_current_user),
):
    ts = (await db.execute(
        select(TestSuite).where(TestSuite.id == suite_id, TestSuite.is_deleted == False)
    )).scalar_one_or_none()
    if not ts:
        raise HTTPException(status_code=404, detail="测试套不存在")
    ts.is_deleted = True
    ts.updated_at = datetime.utcnow()
    await _write_audit(db, current_user.username, "testsuite_delete",
                       target_name=ts.name,
                       detail=f"删除测试套: {ts.name}",
                       module="认证测试套")
    await db.commit()


@router.get("/export")
async def export_testcases_bundle(
    db: AsyncSession = Depends(get_db),
    _: SystemUser = Depends(get_current_user),
):
    """导出测试套、测例及脚本（JSON bundle）。"""
    suites = (await db.execute(
        select(TestSuite).where(TestSuite.is_deleted == False).order_by(TestSuite.id)
    )).scalars().all()
    cases = (await db.execute(
        select(TestCase).where(TestCase.is_deleted == False).order_by(TestCase.case_id)
    )).scalars().all()

    return {
        "format": "testcases_bundle_v1",
        "exported_at": _utcnow().isoformat(),
        "test_suites": [_ts_out(s) for s in suites],
        "test_cases": [_tc_out(c) for c in cases],
    }


@router.post("/import")
async def import_testcases_bundle(
    body: TestcasesImportPayload = Body(...),
    db: AsyncSession = Depends(get_db),
    current_user: SystemUser = Depends(get_current_user),
):
    """测例导入功能已屏蔽。"""
    raise HTTPException(status_code=403, detail="测例导入功能已禁用")



@router.get("/recycle-bin/cases")
async def list_deleted_cases(
    page: int = Query(1, ge=1),
    page_size: int = Query(100, ge=1, le=500),
    db: AsyncSession = Depends(get_db),
    _: SystemUser = Depends(get_current_user),
):
    q = select(TestCase).where(TestCase.is_deleted == True).order_by(
        func.coalesce(TestCase.deleted_at, TestCase.updated_at, TestCase.created_at).desc(),
        TestCase.id.desc()
    )

    total = (await db.execute(select(func.count()).select_from(q.subquery()))).scalar()
    rows = (await db.execute(q.offset((page - 1) * page_size).limit(page_size))).scalars().all()

    items = []
    for r in rows:
        d = _tc_out(r)
        d.update(_case_recycle_meta(r))
        items.append(d)

    return {"total": total, "items": items}


@router.post("/recycle-bin/cases/{case_id_or_id}/restore")
async def restore_deleted_case(
    case_id_or_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: SystemUser = Depends(get_current_user),
):
    if case_id_or_id.isdigit():
        q = select(TestCase).where(TestCase.id == int(case_id_or_id), TestCase.is_deleted == True)
    else:
        q = select(TestCase).where(TestCase.case_id == case_id_or_id, TestCase.is_deleted == True)
    tc = (await db.execute(q)).scalar_one_or_none()
    if not tc:
        raise HTTPException(status_code=404, detail="回收站中未找到该测例")

    tc.is_deleted = False
    tc.deleted_at = None
    tc.updated_at = _utcnow()

    await _write_audit(
        db, current_user.username, "testcase_restore",
        target_name=tc.case_id,
        detail=f"恢复测例: {tc.case_id} {tc.name}",
        module="认证测例"
    )
    await db.commit()
    await db.refresh(tc)
    return _tc_out(tc)


@router.delete("/recycle-bin/cases/{case_id_or_id}")
async def hard_delete_case(
    case_id_or_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: SystemUser = Depends(get_current_user),
):
    if case_id_or_id.isdigit():
        q = select(TestCase).where(TestCase.id == int(case_id_or_id), TestCase.is_deleted == True)
    else:
        q = select(TestCase).where(TestCase.case_id == case_id_or_id, TestCase.is_deleted == True)
    tc = (await db.execute(q)).scalar_one_or_none()
    if not tc:
        raise HTTPException(status_code=404, detail="回收站中未找到该测例")

    await db.execute(
        sql_delete(TestCase).where(TestCase.id == tc.id)
    )

    # 双保险：剔除所有测试套残留引用
    suites = (await db.execute(select(TestSuite).where(TestSuite.is_deleted == False))).scalars().all()
    for suite in suites:
        ids = _json_load(suite.case_ids, [])
        new_ids = [x for x in ids if x != tc.case_id]
        if new_ids != ids:
            suite.case_ids = _json_dump(new_ids)
            suite.updated_at = _utcnow()

    await _write_audit(
        db, current_user.username, "testcase_hard_delete",
        target_name=tc.case_id,
        detail=f"彻底删除测例: {tc.case_id} {tc.name}",
        module="认证测例"
    )
    await db.commit()
    return {"code": 0, "message": "已彻底删除"}


@router.post("/recycle-bin/cleanup")
async def cleanup_deleted_cases(
    db: AsyncSession = Depends(get_db),
    current_user: SystemUser = Depends(get_current_user),
):
    removed = await _purge_expired_deleted_cases(db)
    await _write_audit(
        db, current_user.username, "testcase_cleanup",
        detail=f"回收站自动清理过期测例: {removed} 条",
        module="认证测例"
    )
    await db.commit()
    return {"code": 0, "message": "清理完成", "data": {"removed": removed}}


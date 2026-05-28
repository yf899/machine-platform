import asyncio
import csv
import io
import json
import logging
from datetime import datetime
from typing import Optional

import asyncssh

from fastapi import APIRouter, Depends, HTTPException, Query, status, BackgroundTasks
from fastapi.responses import StreamingResponse
from sqlalchemy import select, func, or_, asc, desc, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import get_current_user
from app.collector import collect_machine, test_connection
from app.database import get_db
from app.models import Machine, AuditLog, SystemUser
from app.schemas import (
    MachineCreate, MachineUpdate, MachineOut, MachineListResponse,
    RefreshResponse, TestConnectRequest, TestConnectResponse
)
from app.security import encrypt_password, decrypt_password

router = APIRouter(prefix="/machines", tags=["机器管理"])
logger = logging.getLogger(__name__)


def _apply_collect_result(machine: Machine, result):
    """将采集结果写入 Machine 对象"""
    machine.status = result.status
    machine.collect_error = result.error or None
    machine.last_collect_time = datetime.utcnow()
    if result.success:
        machine.os_type = result.os_type
        machine.os_version = result.os_version
        machine.cpu_model = result.cpu_model
        machine.cpu_arch = result.cpu_arch
        machine.cpu_cores = result.cpu_cores
        machine.cpu_usage = result.cpu_usage
        machine.mem_total = result.mem_total
        machine.mem_used = result.mem_used
        machine.mem_usage = result.mem_usage
        machine.disk_total = result.disk_total
        machine.disk_used = result.disk_used
        machine.disk_usage = result.disk_usage
        machine.gpu_model = result.gpu_model
        machine.gpu_count = result.gpu_count
        machine.gpu_util = result.gpu_util
        machine.gpu_mem_usage = result.gpu_mem_usage
        machine.gpu_temperature = result.gpu_temperature
        machine.cpu_temperature = result.cpu_temperature
        machine.uptime = result.uptime
        machine.kernel_version = result.kernel_version
        if result.hmsw_version:
            machine.hmsw_version = result.hmsw_version
        if result.daodao_version:
            machine.daodao_version = result.daodao_version
        if result.firmware_version:
            machine.firmware_version = result.firmware_version
        if result.lanyue_version:
            machine.lanyue_version = result.lanyue_version


async def _write_audit(db: AsyncSession, operator: str, action: str,
                       ip: str = None, name: str = None, detail: str = None):
    log = AuditLog(
        operator=operator, action=action,
        target_ip=ip, target_name=name, detail=detail
    )
    db.add(log)
    await db.commit()


# ─── 列表 ───────────────────────────────────────────────────────────────
@router.get("", response_model=MachineListResponse)
async def list_machines(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=1000),
    search: Optional[str] = Query(None),
    status_filter: Optional[str] = Query(None, alias="status"),
    sort_by: Optional[str] = Query(None),
    sort_order: Optional[str] = Query("desc"),
    db: AsyncSession = Depends(get_db),
    current_user: SystemUser = Depends(get_current_user),
):
    # 允许排序的字段白名单
    SORTABLE = {
        "id", "name", "ip", "status", "user",
        "os_type", "os_version", "kernel_version",
        "hmsw_version", "daodao_version", "firmware_version", "lanyue_version",
        "cpu_model", "cpu_arch", "cpu_cores", "cpu_usage", "cpu_temperature",
        "mem_usage", "disk_usage",
        "gpu_model", "gpu_count", "gpu_util", "gpu_temperature",
        "last_collect_time",
    }
    query = select(Machine).where(Machine.is_deleted == False)

    if search:
        like = f"%{search}%"
        query = query.where(
            or_(
                Machine.name.like(like),
                Machine.ip.like(like),
                Machine.user.like(like),
                Machine.os_type.like(like),
                Machine.purpose.like(like),
            )
        )
    if status_filter:
        query = query.where(Machine.status == status_filter)

    count_query = select(func.count()).select_from(query.subquery())
    total_result = await db.execute(count_query)
    total = total_result.scalar()

    # 全局状态统计（不受分页影响，但保留搜索条件）
    status_counts = await db.execute(
        select(Machine.status, func.count(Machine.id))
        .where(Machine.is_deleted == False)
        .group_by(Machine.status)
    )
    status_map = {row[0]: row[1] for row in status_counts}

    # 动态排序：字段在白名单内才生效，否则默认 id desc
    if sort_by and sort_by in SORTABLE:
        col = getattr(Machine, sort_by)
        order_expr = asc(col) if sort_order == "asc" else desc(col)
        # NULL 值排最后（SQLite 默认 NULL 排最小，升序时排前面，体验不好）
        query = query.order_by(col.is_(None), order_expr)
    else:
        query = query.order_by(Machine.id.desc())

    query = query.offset((page - 1) * page_size).limit(page_size)
    result = await db.execute(query)
    machines = result.scalars().all()

    return MachineListResponse(
        total=total, page=page, page_size=page_size,
        items=[MachineOut.model_validate(m) for m in machines],
        online_count=status_map.get("online", 0),
        offline_count=status_map.get("offline", 0),
        failed_count=status_map.get("collecting_failed", 0),
    )


# ─── 导出 CSV ───────────────────────────────────────────────────────────
@router.get("/export")
async def export_machines(
    db: AsyncSession = Depends(get_db),
    current_user: SystemUser = Depends(get_current_user),
):
    """导出所有机器信息为 CSV 文件"""
    result = await db.execute(
        select(Machine).where(Machine.is_deleted == False).order_by(Machine.id)
    )
    machines = result.scalars().all()

    HEADERS = [
        "ID", "机器名称", "IP地址", "状态", "使用人", "用途", "用户名",
        "操作系统", "系统版本", "内核版本",
        "HMSW版本", "大道版本", "固件版本", "揽月版本",
        "CPU型号", "CPU架构", "CPU核数", "CPU使用率(%)", "CPU温度(°C)",
        "内存已用", "内存总量", "内存使用率(%)",
        "磁盘已用", "磁盘总量", "磁盘使用率(%)",
        "AI卡型号", "AI卡数量", "AI卡利用率(%)", "AI卡显存", "AI卡温度(°C)",
        "运行时长", "最后采集时间", "创建时间",
    ]

    def row(m: Machine):
        def fmt_dt(dt):
            return dt.strftime("%Y-%m-%d %H:%M:%S") if dt else ""

        status_map = {"online": "在线", "offline": "离线",
                      "collecting_failed": "采集失败", "unknown": "未知"}
        return [
            m.id, m.name, m.ip,
            status_map.get(m.status, m.status or ""),
            m.user or "", m.purpose or "", m.username or "",
            m.os_type or "", m.os_version or "", m.kernel_version or "",
            m.hmsw_version or "", m.daodao_version or "", m.firmware_version or "", m.lanyue_version or "",
            m.cpu_model or "", m.cpu_arch or "",
            m.cpu_cores if m.cpu_cores is not None else "",
            f"{m.cpu_usage:.1f}" if m.cpu_usage is not None else "",
            f"{m.cpu_temperature:.1f}" if m.cpu_temperature is not None else "",
            m.mem_used or "", m.mem_total or "",
            f"{m.mem_usage:.1f}" if m.mem_usage is not None else "",
            m.disk_used or "", m.disk_total or "",
            f"{m.disk_usage:.1f}" if m.disk_usage is not None else "",
            m.gpu_model or "",
            m.gpu_count if m.gpu_count is not None else "",
            f"{m.gpu_util:.1f}" if m.gpu_util is not None else "",
            m.gpu_mem_usage or "",
            f"{m.gpu_temperature:.1f}" if m.gpu_temperature is not None else "",
            m.uptime or "",
            fmt_dt(m.last_collect_time),
            fmt_dt(m.created_at),
        ]

    # 写入 BOM，确保 Excel 正确识别 UTF-8
    buf = io.StringIO()
    buf.write("\ufeff")
    writer = csv.writer(buf)
    writer.writerow(HEADERS)
    for m in machines:
        writer.writerow(row(m))

    buf.seek(0)
    filename = f"machines_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv"
    return StreamingResponse(
        iter([buf.getvalue()]),
        media_type="text/csv; charset=utf-8-sig",
        headers={"Content-Disposition": f"attachment; filename={filename}"},
    )


# ─── 新增 ───────────────────────────────────────────────────────────────
@router.post("", response_model=MachineOut, status_code=status.HTTP_201_CREATED)
async def create_machine(
    body: MachineCreate,
    db: AsyncSession = Depends(get_db),
    current_user: SystemUser = Depends(get_current_user),
):
    from sqlalchemy.exc import IntegrityError, SQLAlchemyError

    # 检查活跃记录中是否 IP 重复
    existing = await db.execute(
        select(Machine).where(Machine.ip == body.ip, Machine.is_deleted == False)
    )
    if existing.scalar_one_or_none():
        raise HTTPException(status_code=400, detail=f"IP {body.ip} 已存在")

    # 检查是否有软删除的同 IP 记录 —— 若有则恢复并更新字段，而非拒绝
    deleted_res = await db.execute(
        select(Machine).where(Machine.ip == body.ip, Machine.is_deleted == True)
    )
    machine = deleted_res.scalar_one_or_none()
    audit_action = "create"
    if machine:
        # 恢复已删除记录，覆盖所有手动字段
        machine.name = body.name
        machine.user = body.user
        machine.purpose = body.purpose
        machine.username = body.username
        machine.password_enc = encrypt_password(body.password)
        machine.daodao_version = body.daodao_version
        machine.lanyue_version = body.lanyue_version
        machine.is_deleted = False
        machine.status = "unknown"
        machine.collect_error = None
        machine.updated_at = datetime.utcnow()
        audit_action = "restore"
        logger.info(f"恢复已删除机器 {body.ip} (id={machine.id})")
    else:
        machine = Machine(
            name=body.name,
            ip=body.ip,
            user=body.user,
            purpose=body.purpose,
            username=body.username,
            password_enc=encrypt_password(body.password),
            daodao_version=body.daodao_version,
            lanyue_version=body.lanyue_version,
            status="unknown",
        )
        db.add(machine)

    try:
        await db.flush()
    except IntegrityError as e:
        await db.rollback()
        err_str = str(e.orig) if e.orig else str(e)
        logger.error(f"新增/恢复机器数据库约束错误 {body.ip}: {err_str}")
        if "UNIQUE" in err_str.upper():
            raise HTTPException(status_code=400, detail="机器名称或IP已存在（数据库唯一约束冲突）")
        raise HTTPException(status_code=400, detail=f"数据写入失败: {err_str}")
    except SQLAlchemyError as e:
        await db.rollback()
        logger.error(f"新增/恢复机器数据库错误 {body.ip}: {e}")
        raise HTTPException(status_code=500, detail=f"数据库错误: {e}")

    try:
        result = await collect_machine(body.ip, body.username, body.password)
        _apply_collect_result(machine, result)
    except Exception as e:
        logger.error(f"新增/恢复采集失败 {body.ip}: {e}")
        machine.status = "offline"
        machine.collect_error = "采集失败，请检查网络或认证信息"

    try:
        await db.commit()
        await db.refresh(machine)
    except IntegrityError as e:
        await db.rollback()
        err_str = str(e.orig) if e.orig else str(e)
        logger.error(f"新增/恢复机器 commit 失败 {body.ip}: {err_str}")
        raise HTTPException(status_code=400, detail=f"保存失败: {err_str}")

    action_desc = "恢复机器" if audit_action == "restore" else "新增机器"
    await _write_audit(db, current_user.username, audit_action, body.ip, body.name,
                       f"{action_desc} {body.name}（通过导入）")
    return MachineOut.model_validate(machine)


# ─── 批量刷新（固定路径，必须在 /{machine_id} 之前）─────────────────
@router.post("/batch-refresh")
async def batch_refresh(
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
    current_user: SystemUser = Depends(get_current_user),
):
    result = await db.execute(
        select(Machine).where(Machine.is_deleted == False, Machine.status == "online")
    )
    machines = result.scalars().all()

    async def do_batch():
        import asyncio
        from app.database import AsyncSessionLocal
        semaphore = asyncio.Semaphore(10)

        async def refresh_one(m_id: int, m_ip: str, m_user: str, m_pwd_enc: str):
            async with semaphore:
                async with AsyncSessionLocal() as s:
                    res2 = await s.execute(select(Machine).where(Machine.id == m_id))
                    m = res2.scalar_one_or_none()
                    if not m:
                        return
                    plain = decrypt_password(m_pwd_enc)
                    cr = await collect_machine(m_ip, m_user, plain)
                    _apply_collect_result(m, cr)
                    m.updated_at = datetime.utcnow()
                    await s.commit()

        tasks = [refresh_one(m.id, m.ip, m.username, m.password_enc) for m in machines]
        await asyncio.gather(*tasks, return_exceptions=True)

    background_tasks.add_task(do_batch)
    return {"code": 0, "message": f"已触发 {len(machines)} 台在线机器异步刷新"}


# ─── 测试连接（固定路径，必须在 /{machine_id} 之前）─────────────────
@router.post("/test-connect", response_model=TestConnectResponse)
async def test_connect(
    body: TestConnectRequest,
    current_user: SystemUser = Depends(get_current_user),
):
    ok, msg = await test_connection(body.ip, body.username, body.password)
    return TestConnectResponse(success=ok, message=msg)


# ─── 详情 ───────────────────────────────────────────────────────────────
@router.get("/{machine_id}", response_model=MachineOut)
async def get_machine(
    machine_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: SystemUser = Depends(get_current_user),
):
    result = await db.execute(
        select(Machine).where(Machine.id == machine_id, Machine.is_deleted == False)
    )
    machine = result.scalar_one_or_none()
    if not machine:
        raise HTTPException(status_code=404, detail="机器不存在")
    return MachineOut.model_validate(machine)


# ─── 修改 ───────────────────────────────────────────────────────────────
@router.put("/{machine_id}", response_model=MachineOut)
async def update_machine(
    machine_id: int,
    body: MachineUpdate,
    db: AsyncSession = Depends(get_db),
    current_user: SystemUser = Depends(get_current_user),
):
    result = await db.execute(
        select(Machine).where(Machine.id == machine_id, Machine.is_deleted == False)
    )
    machine = result.scalar_one_or_none()
    if not machine:
        raise HTTPException(status_code=404, detail="机器不存在")

    new_ip = body.ip
    if new_ip and new_ip != machine.ip:
        conflict = await db.execute(
            select(Machine).where(
                Machine.ip == new_ip, Machine.is_deleted == False, Machine.id != machine_id
            )
        )
        if conflict.scalar_one_or_none():
            raise HTTPException(status_code=400, detail=f"IP {new_ip} 已被其他机器使用")
        machine.ip = new_ip

    if body.name is not None:
        machine.name = body.name
    if body.user is not None:
        machine.user = body.user
    if body.purpose is not None:
        machine.purpose = body.purpose
    if body.username is not None:
        machine.username = body.username
    if body.password:
        machine.password_enc = encrypt_password(body.password)
    if body.daodao_version is not None:
        machine.daodao_version = body.daodao_version
    if body.lanyue_version is not None:
        machine.lanyue_version = body.lanyue_version

    machine.updated_at = datetime.utcnow()
    await db.commit()
    await db.refresh(machine)
    await _write_audit(db, current_user.username, "update", machine.ip, machine.name, "修改机器信息")
    return MachineOut.model_validate(machine)


# ─── 删除 ───────────────────────────────────────────────────────────────
@router.delete("/{machine_id}")
async def delete_machine(
    machine_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: SystemUser = Depends(get_current_user),
):
    result = await db.execute(
        select(Machine).where(Machine.id == machine_id, Machine.is_deleted == False)
    )
    machine = result.scalar_one_or_none()
    if not machine:
        raise HTTPException(status_code=404, detail="机器不存在")

    machine.is_deleted = True
    machine.updated_at = datetime.utcnow()
    await db.commit()
    await _write_audit(db, current_user.username, "delete", machine.ip, machine.name, f"删除机器 {machine.name}")
    return {"code": 0, "message": "删除成功"}


# ─── 刷新（单机采集）──────────────────────────────────────────────────
@router.post("/{machine_id}/refresh", response_model=RefreshResponse)
async def refresh_machine(
    machine_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: SystemUser = Depends(get_current_user),
):
    result = await db.execute(
        select(Machine).where(Machine.id == machine_id, Machine.is_deleted == False)
    )
    machine = result.scalar_one_or_none()
    if not machine:
        raise HTTPException(status_code=404, detail="机器不存在")

    plain_pwd = decrypt_password(machine.password_enc)
    collect_result = await collect_machine(machine.ip, machine.username, plain_pwd)
    _apply_collect_result(machine, collect_result)
    machine.updated_at = datetime.utcnow()
    await db.commit()
    await db.refresh(machine)
    await _write_audit(db, current_user.username, "refresh", machine.ip, machine.name, "手动刷新采集")

    return RefreshResponse(
        success=collect_result.success,
        message=collect_result.error or "采集成功",
        data=MachineOut.model_validate(machine),
    )



# ─── 依赖检查部署 ────────────────────────────────────────────────────────

# 依赖名称列表（用于前端预显示）
DEP_NAMES = ["python3", "pip3", "pytest", "numpy", "docker", "uv"]


def _classify_linux(os_type: str) -> str:
    """
    根据 os_type 字符串归类 Linux 包管理器族。
    返回: 'debian' | 'rhel' | 'alpine' | 'unknown'
    """
    t = (os_type or "").lower()
    # debian 系：Ubuntu、Debian、麒麟(Kylin)、bianbu、deepin、UOS、Linx、统信 等
    if any(k in t for k in ["ubuntu", "debian", "kylin", "bianbu", "deepin", "uos",
                             "linx", "统信", "银河", "kali", "raspbian", "mint",
                             "elementary", "pop!_os", "zorin"]):
        return "debian"
    # RHEL 系：CentOS、RHEL、Fedora、Rocky、AlmaLinux、openEuler、龙蜥(Anolis)、麒麟(部分版本)
    if any(k in t for k in ["centos", "rhel", "fedora", "rocky", "alma", "openeuler",
                             "anolis", "oracle", "scientific", "amazon linux", "red hat"]):
        return "rhel"
    # Alpine
    if "alpine" in t:
        return "alpine"
    return "unknown"


def _get_deps_for_os(os_kind: str) -> list:
    """
    根据系统类型返回依赖列表，每项: (name, check_cmd, install_cmds: list[str])
    install_cmds 按序尝试，任意一条成功即认为安装成功。
    """
    if os_kind == "windows":
        # Windows：用 powershell / winget / pip
        return [
            ("python3",
             "powershell -NoProfile -Command \"python --version 2>$null; python3 --version 2>$null\" ",
             ["winget install --id Python.Python.3 -e --silent --accept-source-agreements --accept-package-agreements"]),
            ("pip3",
             "powershell -NoProfile -Command \"pip --version 2>$null\" ",
             ["powershell -NoProfile -Command \"python -m ensurepip --upgrade\""]),
            ("pytest",
             "powershell -NoProfile -Command \"pytest --version 2>$null\" ",
             ["powershell -NoProfile -Command \"pip install pytest\""]),
            ("numpy",
             "powershell -NoProfile -Command \"python -c 'import numpy; print(numpy.__version__)' 2>$null\" ",
             ["powershell -NoProfile -Command \"pip install numpy\""]),
            ("docker",
             "powershell -NoProfile -Command \"docker --version 2>$null\" ",
             ["winget install --id Docker.DockerDesktop -e --silent --accept-source-agreements --accept-package-agreements"]),
            ("uv",
             "powershell -NoProfile -Command \"uv --version 2>$null\" ",
             ["powershell -NoProfile -Command \"pip install uv\""]),
        ]

    if os_kind == "debian":
        pip_install = (
            "python3 -m pip install --break-system-packages {pkg} 2>/dev/null "
            "|| pip3 install {pkg} 2>/dev/null "
            "|| sudo pip3 install {pkg}"
        )
        docker_install = (
            "sudo apt-get update -qq && "
            "sudo apt-get install -y ca-certificates curl gnupg lsb-release && "
            "curl -fsSL https://download.docker.com/linux/$(. /etc/os-release; echo \"$ID\")/gpg "
            "  | sudo gpg --dearmor -o /usr/share/keyrings/docker-archive-keyring.gpg 2>/dev/null; "
            "echo \"deb [arch=$(dpkg --print-architecture) signed-by=/usr/share/keyrings/docker-archive-keyring.gpg] "
            "  https://download.docker.com/linux/$(. /etc/os-release; echo \"$ID\") "
            "  $(lsb_release -cs) stable\" | sudo tee /etc/apt/sources.list.d/docker.list > /dev/null && "
            "sudo apt-get update -qq && "
            "sudo apt-get install -y docker-ce docker-ce-cli containerd.io docker-compose-plugin"
        )
        return [
            ("python3",
             "which python3 && python3 --version",
             ["sudo apt-get install -y python3 python3-dev python3-pip"]),
            ("pip3",
             "which pip3 && pip3 --version",
             ["sudo apt-get install -y python3-pip"]),
            ("pytest",
             "which pytest && pytest --version",
             [pip_install.format(pkg="pytest"), "sudo apt-get install -y python3-pytest"]),
            ("numpy",
             "python3 -c 'import numpy; print(numpy.__version__)'",
             [pip_install.format(pkg="numpy"), "sudo apt-get install -y python3-numpy"]),
            ("docker",
             "which docker && docker --version",
             [docker_install, "sudo apt-get install -y docker.io"]),
            ("uv",
             "export PATH=\"$HOME/.local/bin:$PATH\"; which uv && uv --version",
             ["pip3 install uv 2>/dev/null || pip install uv 2>/dev/null || "
              "curl -LsSf https://astral.sh/uv/install.sh | sh"]),
        ]

    if os_kind == "rhel":
        # CentOS/RHEL/Fedora/Rocky/AlmaLinux/openEuler/Anolis
        pkg_mgr = (
            "dnf install -y {pkg} 2>/dev/null || yum install -y {pkg}"
        )
        pip_install = (
            "python3 -m pip install --break-system-packages {pkg} 2>/dev/null "
            "|| pip3 install {pkg}"
        )
        docker_install = (
            "sudo dnf config-manager --add-repo https://download.docker.com/linux/centos/docker-ce.repo 2>/dev/null "
            "|| sudo yum-config-manager --add-repo https://download.docker.com/linux/centos/docker-ce.repo; "
            "sudo dnf install -y docker-ce docker-ce-cli containerd.io docker-compose-plugin 2>/dev/null "
            "|| sudo yum install -y docker-ce docker-ce-cli containerd.io"
        )
        return [
            ("python3",
             "which python3 && python3 --version",
             [pkg_mgr.format(pkg="python3 python3-devel python3-pip")]),
            ("pip3",
             "which pip3 && pip3 --version",
             [pkg_mgr.format(pkg="python3-pip"),
              "python3 -m ensurepip --upgrade"]),
            ("pytest",
             "which pytest && pytest --version",
             [pip_install.format(pkg="pytest")]),
            ("numpy",
             "python3 -c 'import numpy; print(numpy.__version__)'",
             [pip_install.format(pkg="numpy")]),
            ("docker",
             "which docker && docker --version",
             [docker_install]),
            ("uv",
             "export PATH=\"$HOME/.local/bin:$PATH\"; which uv && uv --version",
             ["pip3 install uv 2>/dev/null || pip install uv 2>/dev/null || "
              "curl -LsSf https://astral.sh/uv/install.sh | sh"]),
        ]

    if os_kind == "alpine":
        return [
            ("python3",
             "which python3 && python3 --version",
             ["apk add --no-cache python3 py3-pip"]),
            ("pip3",
             "which pip3 && pip3 --version",
             ["apk add --no-cache py3-pip"]),
            ("pytest",
             "which pytest && pytest --version",
             ["pip3 install pytest", "apk add --no-cache py3-pytest"]),
            ("numpy",
             "python3 -c 'import numpy; print(numpy.__version__)'",
             ["pip3 install numpy", "apk add --no-cache py3-numpy"]),
            ("docker",
             "which docker && docker --version",
             ["apk add --no-cache docker docker-cli"]),
            ("uv",
             "export PATH=\"$HOME/.local/bin:$PATH\"; which uv && uv --version",
             ["pip3 install uv 2>/dev/null || "
              "curl -LsSf https://astral.sh/uv/install.sh | sh"]),
        ]

    # unknown linux：逐个尝试 apt → yum/dnf → 通用 pip
    return [
        ("python3",
         "which python3 && python3 --version",
         ["sudo apt-get install -y python3 python3-pip 2>/dev/null || "
          "sudo dnf install -y python3 python3-pip 2>/dev/null || "
          "sudo yum install -y python3 python3-pip"]),
        ("pip3",
         "which pip3 && pip3 --version",
         ["sudo apt-get install -y python3-pip 2>/dev/null || "
          "sudo dnf install -y python3-pip 2>/dev/null || "
          "python3 -m ensurepip --upgrade"]),
        ("pytest",
         "which pytest && pytest --version",
         ["pip3 install pytest 2>/dev/null || pip install pytest"]),
        ("numpy",
         "python3 -c 'import numpy; print(numpy.__version__)'",
         ["pip3 install numpy 2>/dev/null || pip install numpy"]),
        ("docker",
         "which docker && docker --version",
         ["sudo apt-get install -y docker.io 2>/dev/null || "
          "sudo dnf install -y docker-ce 2>/dev/null || "
          "sudo yum install -y docker"]),
        ("uv",
         "export PATH=\"$HOME/.local/bin:$PATH\"; which uv && uv --version",
         ["pip3 install uv 2>/dev/null || pip install uv 2>/dev/null || "
          "curl -LsSf https://astral.sh/uv/install.sh | sh"]),
    ]


async def _ssh_run(conn, cmd: str, timeout: int = 120, sudo_password: str = ""):
    """执行命令，返回 (exit_code, stdout, stderr)。
    若命令中含 sudo 且提供了 sudo_password，则自动通过 sudo -S 传入密码，
    避免非交互式 SSH 会话中出现 'sudo: a terminal is required to authenticate' 错误。
    """
    if sudo_password and "sudo" in cmd:
        # 将 sudo 替换为 echo 'pwd' | sudo -S（仅替换独立的 sudo 关键字）
        import re
        safe_pwd = sudo_password.replace("'", "'\\''")
        cmd = re.sub(r'\bsudo\b', f"echo '{safe_pwd}' | sudo -S", cmd)
    try:
        result = await asyncio.wait_for(
            conn.run(cmd, check=False),
            timeout=timeout,
        )
        return (
            result.exit_status,
            (result.stdout or "").strip(),
            (result.stderr or "").strip(),
        )
    except asyncio.TimeoutError:
        return -1, "", f"[执行超时 {timeout}s]"
    except Exception as e:
        return -1, "", str(e)


async def _detect_os_kind(conn, sudo_password: str = "") -> tuple[str, str]:
    """探测 OS 类型，返回 (os_kind, os_label)"""
    # 先试 uname
    _, uname, _ = await _ssh_run(conn, "uname -s 2>/dev/null", timeout=10, sudo_password=sudo_password)
    if uname.lower().startswith("linux"):
        # 读发行版信息
        _, os_raw, _ = await _ssh_run(
            conn,
            "cat /etc/os-release 2>/dev/null || cat /etc/issue 2>/dev/null | head -1",
            timeout=10,
            sudo_password=sudo_password,
        )
        os_label = ""
        for line in os_raw.splitlines():
            if line.startswith("PRETTY_NAME="):
                os_label = line.split("=", 1)[1].strip().strip('"')
                break
            if line.startswith("NAME=") and not os_label:
                os_label = line.split("=", 1)[1].strip().strip('"')
        if not os_label:
            os_label = os_raw.splitlines()[0] if os_raw else "Linux"
        return _classify_linux(os_label), os_label

    # Windows（OpenSSH 在 Windows 上 uname 可能输出 MINGW / 空）
    _, ps_out, _ = await _ssh_run(
        conn,
        "powershell -NoProfile -Command \"[System.Environment]::OSVersion.VersionString\" 2>/dev/null",
        timeout=10,
        sudo_password=sudo_password,
    )
    if ps_out:
        return "windows", ps_out.splitlines()[0]

    return "unknown", "Unknown OS"


@router.get("/{machine_id}/check-deps-stream")
async def check_deps_stream(
    machine_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: SystemUser = Depends(get_current_user),
):
    """SSE 流式检查并安装依赖，自动识别 OS 类型，逐项推送进度"""
    result_row = await db.execute(
        select(Machine).where(Machine.id == machine_id, Machine.is_deleted == False)
    )
    machine = result_row.scalar_one_or_none()
    if not machine:
        raise HTTPException(status_code=404, detail="机器不存在")

    plain_pwd = decrypt_password(machine.password_enc)
    machine_ip = machine.ip
    machine_name = machine.name
    username = machine.username

    async def event_generator():
        items = []
        try:
            async with asyncssh.connect(
                host=machine_ip,
                username=username,
                password=plain_pwd,
                known_hosts=None,
                connect_timeout=15,
            ) as conn:
                # 先探测 OS
                yield f"data: {json.dumps({'type': 'os_detecting'}, ensure_ascii=False)}\n\n"
                os_kind, os_label = await _detect_os_kind(conn, sudo_password=plain_pwd)
                yield f"data: {json.dumps({'type': 'os_detected', 'os_kind': os_kind, 'os_label': os_label}, ensure_ascii=False)}\n\n"

                deps = _get_deps_for_os(os_kind)

                for dep_name, check_cmd, install_cmds in deps:
                    # 推送 checking
                    yield f"data: {json.dumps({'type': 'checking', 'name': dep_name}, ensure_ascii=False)}\n\n"
                    chk_code, chk_out, chk_err = await _ssh_run(conn, check_cmd, timeout=30, sudo_password=plain_pwd)
                    installed = chk_code == 0 and bool(chk_out)

                    if installed:
                        item = {"name": dep_name, "status": "already_installed",
                                "message": "已安装", "detail": chk_out.splitlines()[-1] if chk_out else ""}
                    else:
                        # 逐条尝试安装命令
                        item = None
                        for idx, inst_cmd in enumerate(install_cmds):
                            label = f"方案{idx+1}/{len(install_cmds)}" if len(install_cmds) > 1 else ""
                            yield f"data: {json.dumps({'type': 'installing', 'name': dep_name, 'label': label}, ensure_ascii=False)}\n\n"
                            inst_code, inst_out, inst_err = await _ssh_run(conn, inst_cmd, timeout=600, sudo_password=plain_pwd)
                            if inst_code == 0:
                                item = {"name": dep_name, "status": "installed",
                                        "message": "安装成功",
                                        "detail": (inst_out or inst_err or "")[-800:]}
                                break
                            # 本条失败，记录错误，继续下一条
                            last_err = (inst_err or inst_out or f"exit code {inst_code}")[-800:]

                        if item is None:
                            item = {"name": dep_name, "status": "failed",
                                    "message": "安装失败",
                                    "detail": last_err}

                    items.append(item)
                    yield f"data: {json.dumps({'type': 'item', **item}, ensure_ascii=False)}\n\n"

        except (asyncssh.DisconnectError, asyncssh.PermissionDenied, OSError, ConnectionRefusedError) as e:
            yield f"data: {json.dumps({'type': 'error', 'message': f'SSH连接失败: {e}'}, ensure_ascii=False)}\n\n"
            return
        except Exception as e:
            yield f"data: {json.dumps({'type': 'error', 'message': f'执行出错: {e}'}, ensure_ascii=False)}\n\n"
            return

        total = len(items)
        already = sum(1 for i in items if i["status"] == "already_installed")
        success = sum(1 for i in items if i["status"] == "installed")
        failed  = sum(1 for i in items if i["status"] == "failed")

        try:
            await _write_audit(
                db, current_user.username, "check_deps", machine_ip, machine_name,
                f"依赖检查部署：共{total}项，已安装{already}项，新安装{success}项，失败{failed}项"
            )
        except Exception:
            pass

        summary = f"共{total}项：已安装{already}项，新安装{success}项，失败{failed}项"
        yield f"data: {json.dumps({'type': 'done', 'success': failed == 0, 'summary': summary}, ensure_ascii=False)}\n\n"

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )


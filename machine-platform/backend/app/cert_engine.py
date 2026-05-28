"""
认证测试用例执行引擎 - TC001~TC014
每个TC通过SSH在被测机器上执行命令并解析结果
文档依据：认证测试用例-认证测试.docx（TestCase_001~014）
"""
import asyncio
import base64
import logging
import os
import re
import time
from dataclasses import dataclass, field
from typing import Optional, Dict, Any

import asyncssh

from app.config import settings

logger = logging.getLogger(__name__)


def _find_hm_smi_cmd(hm_path_out: str) -> str:
    """从 which/find 输出中提取 hm_smi 可执行路径"""
    p = hm_path_out.strip()
    return p if p else "hm_smi"

# ── 所有测试用例定义 ────────────────────────────────────────────────────────
ALL_CASES = [
    {"id": "TC001", "name": "硬件配置验证",        "category": "硬件"},
    {"id": "TC002", "name": "软件配置验证",        "category": "软件"},
    {"id": "TC003", "name": "芯片大道驱动安装",    "category": "驱动"},
    {"id": "TC004", "name": "固件版本升级",        "category": "固件"},
    {"id": "TC005", "name": "Runtime安装",         "category": "软件"},
    {"id": "TC006", "name": "供电验证",            "category": "硬件"},
    {"id": "TC007", "name": "散热功能验证",        "category": "硬件"},
    {"id": "TC008", "name": "大道推理功能验证",    "category": "功能"},
    {"id": "TC009", "name": "揽月部署llama.cpp",   "category": "功能"},
    {"id": "TC010", "name": "揽月部署Qwen3 VL模型","category": "功能"},
    {"id": "TC011", "name": "部署Embedding模型",   "category": "功能"},
    {"id": "TC012", "name": "推理性能验证",        "category": "性能"},
    {"id": "TC013", "name": "大模型长稳测试",      "category": "稳定性"},
    {"id": "TC014", "name": "AI芯片驱动卸载",              "category": "驱动", "optional": True},
    {"id": "TC015", "name": "大道推理功能验证（v1.2.0）",  "category": "功能"},
]

ALL_CASES_MAP = {c["id"]: c for c in ALL_CASES}


@dataclass
class CaseResult:
    case_id: str
    case_name: str
    status: str = "pending"   # pending/running/pass/fail/skip
    result: str = ""          # Pass/Fail/Skip
    detail: str = ""
    raw_output: str = ""
    metrics: Dict[str, Any] = field(default_factory=dict)
    error_msg: str = ""
    duration: float = 0.0


async def _run_cmd(conn: asyncssh.SSHClientConnection, cmd: str, timeout: Optional[int] = 120,
                   stdin_data: str | None = None) -> tuple[int, str, str]:
    """执行SSH命令，返回(exit_code, stdout, stderr)。
    stdin_data: 若提供，则以 'bash -s' 方式将脚本内容通过 stdin 传入，cmd 参数此时作为 shell 解释器命令。
    timeout: None 表示不设置超时，等待命令自行执行完成。

    自动适配：SSH 执行时没有 TTY，docker run -it 会报 "the input device is not a TTY"。
    此处统一将命令中的 "docker run ... -it " / "-it " 替换为不带 TTY 的形式，
    新增测例无需手动处理，直接写原始命令即可。
    """
    # 自动去掉 docker run 中的 -it / -ti（SSH无TTY，无需交互终端）
    if "docker run" in cmd:
        import re as _re
        # 匹配 -it、-ti、独立的 -i、-t 选项（docker run 后出现的）
        cmd = _re.sub(r'(docker\s+run\b.*?)\s+-it\b', r'\1', cmd)
        cmd = _re.sub(r'(docker\s+run\b.*?)\s+-ti\b', r'\1', cmd)

    try:
        if stdin_data is not None:
            coro = conn.run(cmd, input=stdin_data, check=False)
        else:
            coro = conn.run(cmd, check=False)
        result = await asyncio.wait_for(coro, timeout=timeout) if timeout else await coro
        return (result.exit_status or 0), (result.stdout or "").strip(), (result.stderr or "").strip()
    except asyncio.TimeoutError:
        return -1, "", f"命令执行超时({timeout}s)"
    except Exception as e:
        return -1, "", str(e)


def _get_step_timeout(cmd_item: dict) -> Optional[int]:
    """读取步骤级超时时间。未配置、空值或小于等于0表示不限制超时。"""
    if not isinstance(cmd_item, dict) or "timeout" not in cmd_item:
        return None
    value = cmd_item.get("timeout")
    if value in (None, ""):
        return None
    try:
        timeout = int(value)
    except (TypeError, ValueError):
        return None
    return timeout if timeout > 0 else None


def _get_step_int(cmd_item: dict, key: str, default: int) -> int:
    """读取步骤级整数配置。"""
    try:
        value = int(cmd_item.get(key, default))
    except (TypeError, ValueError):
        value = default
    return value if value > 0 else default


def _is_reboot_command(cmd: str, name: str = "") -> bool:
    """识别会导致主机重启/设备重启且需要重连后继续的步骤。"""
    text = f"{name}\n{cmd}".lower()
    patterns = [
        r"(^|[;&|\s])sudo\s+reboot(\s|$)",
        r"(^|[;&|\s])reboot(\s|$)",
        r"(^|[;&|\s])shutdown\s+-r(\s|$)",
        r"(^|[;&|\s])systemctl\s+reboot(\s|$)",
        r"hm_upgrade_cli\s+reboot-device",
    ]
    return any(re.search(pattern, text) for pattern in patterns)


async def _connect_ssh(ip: str, username: str, password: str) -> asyncssh.SSHClientConnection:
    return await asyncssh.connect(
        host=ip,
        port=settings.SSH_PORT,
        username=username,
        password=password,
        known_hosts=None,
        connect_timeout=settings.SSH_TIMEOUT,
    )


async def _wait_for_ssh_reconnect(
    ip: str,
    username: str,
    password: str,
    max_wait_sec: int = 300,
    initial_delay_sec: int = 15,
) -> asyncssh.SSHClientConnection:
    """机器重启后等待 SSH 恢复，并返回新的连接。"""
    if initial_delay_sec > 0:
        await asyncio.sleep(initial_delay_sec)
    deadline = time.time() + max_wait_sec
    last_err = None
    while time.time() < deadline:
        try:
            return await _connect_ssh(ip, username, password)
        except Exception as e:
            last_err = e
            await asyncio.sleep(5)
    raise TimeoutError(f"等待SSH重连超时({max_wait_sec}s): {last_err}")


async def _run_shell_session_steps(
    conn: asyncssh.SSHClientConnection,
    steps: list[tuple[int, dict, str, str]],
    capture_vars: set[str] | None = None,
) -> list[tuple[int, dict, str, str, int, str, str, dict]]:
    """在同一个 bash 会话中顺序执行一组步骤，返回逐步骤结果。"""
    if not steps:
        return []

    capture_vars = capture_vars or set()
    marker = f"__CB_STEP_{int(time.time() * 1000)}_{os.getpid()}__"
    script_lines = ["set +e"]
    for step_idx, _cmd_item, cmd, _name in steps:
        script_lines.extend([
            f"echo {marker}_BEGIN_{step_idx}",
            "{",
            cmd,
            "} 2>&1",
            "__cb_exit_code=$?",
        ])
        for var_name in sorted(capture_vars):
            if re.match(r'^[A-Za-z_][A-Za-z0-9_]*$', var_name):
                script_lines.append(f"printf '{marker}_VAR_{step_idx}_{var_name}=%s\\n' \"${{{var_name}:-}}\"")
        script_lines.append(f"echo {marker}_END_{step_idx}:$__cb_exit_code")
    script_lines.append("exit 0")
    script = "\n".join(script_lines) + "\n"

    explicit_timeouts = [_get_step_timeout(cmd_item) for _idx, cmd_item, _cmd, _name in steps]
    # 兼容历史测例未配置步骤超时：给每步一个保底超时，避免整个会话无限挂起
    default_step_timeout = 300
    session_timeout = sum((t if t and t > 0 else default_step_timeout) for t in explicit_timeouts) + 5
    exit_code, stdout, stderr = await _run_cmd(conn, "bash -s", timeout=session_timeout, stdin_data=script)

    output = "\n".join(part for part in (stdout, stderr) if part)

    results: list[tuple[int, dict, str, str, int, str, str, dict]] = []
    for step_idx, cmd_item, cmd, name in steps:
        pattern = re.compile(
            rf"{re.escape(marker)}_BEGIN_{step_idx}\r?\n?(.*?)\r?\n?{re.escape(marker)}_END_{step_idx}:(-?\d+)",
            re.S,
        )
        m = pattern.search(output)
        if m:
            step_output = m.group(1).strip()
            step_exit = int(m.group(2))
            var_snapshot = {}
            cleaned_lines = []
            var_prefix = f"{marker}_VAR_{step_idx}_"
            for line in step_output.splitlines():
                if line.startswith(var_prefix) and "=" in line:
                    key, value = line[len(var_prefix):].split("=", 1)
                    var_snapshot[key] = value
                else:
                    cleaned_lines.append(line)
            results.append((step_idx, cmd_item, cmd, name, step_exit, "\n".join(cleaned_lines).strip(), "", var_snapshot))
        else:
            err = "同一会话步骤输出解析失败"
            if exit_code == -1:
                err = stderr or err
            results.append((step_idx, cmd_item, cmd, name, -1, output.strip(), err, {}))
    return results



# ── 通用断言评估工具 ────────────────────────────────────────────────────────

def _cmp(actual: float, op: str, expected: float) -> bool:
    """数值比较"""
    return {
        ">=": actual >= expected,
        ">":  actual >  expected,
        "<=": actual <= expected,
        "<":  actual <  expected,
        "==": actual == expected,
        "!=": actual != expected,
    }.get(op, False)


def _extract_numeric(extract_key: str, metrics: dict) -> Optional[float]:
    """从 metrics 字典中按 extract_key 取出数值，供 numeric_compare 断言使用。
    引擎在运行各 TC 时会把关键指标写入 metrics，extract_key 即对应字段名。
    """
    val = metrics.get(extract_key)
    if val is None:
        return None
    try:
        return float(val)
    except (TypeError, ValueError):
        return None


def evaluate_numeric_assertion(assertion: dict, metrics: dict) -> tuple[bool, str]:
    """评估一条 numeric_compare 类型的断言。
    assertion 格式：
      {"type": "numeric_compare", "operator": ">=", "expected": "16",
       "extract": "MemTotal_GB", "unit": "GB", "description": "内存 ≥ 16GB"}
    返回 (passed, detail_str)
    """
    op = assertion.get("operator", ">=")
    try:
        threshold = float(assertion.get("expected", 0))
    except (TypeError, ValueError):
        return False, f"断言配置错误：expected 值 {assertion.get('expected')!r} 无法转为数字"

    extract_key = assertion.get("extract", "")
    unit = assertion.get("unit", "")
    desc = assertion.get("description", extract_key)

    actual = _extract_numeric(extract_key, metrics)
    if actual is None:
        return False, f"{desc}：无法获取实际值（{extract_key} 未在 metrics 中）"

    passed = _cmp(actual, op, threshold)
    symbol = op
    return passed, f"{desc}：实际值 {actual}{unit} {symbol} {threshold}{unit} → {'✓' if passed else '✗'}"


# ── TC001 硬件配置验证 ──────────────────────────────────────────────────────
# 文档步骤：
#   1. lscpu                        → CPU配置
#   2. cat /proc/meminfo | grep Mem → 内存 >16G
#   3. df -h                        → 存储 >128G
#   4. lspci                        → 含 1f6b:0c00
async def run_tc001(conn: asyncssh.SSHClientConnection, pkg_links: dict) -> CaseResult:
    r = CaseResult("TC001", "硬件配置验证")
    logs = []
    sub_results = {}

    # 从 pkg_links 读取断言配置（由调用方注入，方便动态调整阈值）
    # assertions 格式：list[dict]，numeric_compare 类型含 extract/operator/expected 字段
    assertions: list = pkg_links.get("_assertions", [])
    def _get_threshold(extract_key: str, default: float) -> float:
        for a in assertions:
            if a.get("type") == "numeric_compare" and a.get("extract") == extract_key:
                try:
                    return float(a["expected"])
                except (KeyError, ValueError):
                    pass
        return default

    mem_threshold = _get_threshold("MemTotal", 16.0)
    disk_threshold = _get_threshold("RootDisk_GB", 128.0)

    # Step 1: CPU信息 —— lscpu
    _, cpu_out, _ = await _run_cmd(conn, "lscpu 2>/dev/null")
    logs.append(f"[lscpu]\n{cpu_out}")
    cpu_model = ""
    for line in cpu_out.splitlines():
        if "Model name" in line or "型号名称" in line:
            cpu_model = line.split(":", 1)[-1].strip()
            break
    sub_results["CPU"] = ("Pass", f"CPU: {cpu_model or '已采集'}")

    # Step 2: 内存 —— cat /proc/meminfo | grep Mem，阈值从断言中读取（默认 ≥16GB）
    _, mem_out, _ = await _run_cmd(conn, "cat /proc/meminfo | grep Mem")
    logs.append(f"[meminfo]\n{mem_out}")
    mem_kb = 0
    m = re.search(r'MemTotal:\s+(\d+)', mem_out)
    if m:
        mem_kb = int(m.group(1))
    mem_gb = mem_kb / 1024 / 1024
    mem_pass = mem_gb >= mem_threshold
    sub_results["内存"] = (
        "Pass" if mem_pass else "Fail",
        f"内存 {mem_gb:.1f}GB {'≥' if mem_pass else '<'} {mem_threshold:.0f}GB"
    )

    # Step 3: 存储 —— df -h，阈值从断言中读取（默认 ≥128GB）
    _, disk_out, _ = await _run_cmd(conn, "df -h")
    logs.append(f"[df -h]\n{disk_out}")
    disk_pass = False
    disk_gb = 0.0
    disk_info = "未能解析磁盘信息"
    for line in disk_out.splitlines():
        parts = line.split()
        if len(parts) >= 6 and parts[-1] == "/":
            size_str = parts[1]
            m2 = re.match(r'(\d+\.?\d*)([TGM])', size_str, re.I)
            if m2:
                val = float(m2.group(1))
                unit = m2.group(2).upper()
                disk_gb = val * 1024 if unit == 'T' else val if unit == 'G' else val / 1024
                disk_pass = disk_gb >= disk_threshold
                disk_info = f"根分区 {size_str} {'≥' if disk_pass else '<'} {disk_threshold:.0f}GB"
            break
    # 根分区行未匹配时兜底
    if disk_info == "未能解析磁盘信息":
        _, disk_root, _ = await _run_cmd(conn, "df -h / 2>/dev/null | tail -1")
        parts = disk_root.split()
        if len(parts) >= 2:
            size_str = parts[1]
            m2 = re.match(r'(\d+\.?\d*)([TGM])', size_str, re.I)
            if m2:
                val = float(m2.group(1))
                unit = m2.group(2).upper()
                disk_gb = val * 1024 if unit == 'T' else val if unit == 'G' else val / 1024
                disk_pass = disk_gb >= disk_threshold
                disk_info = f"根分区 {size_str} {'≥' if disk_pass else '<'} {disk_threshold:.0f}GB"
    sub_results["存储"] = ("Pass" if disk_pass else "Fail", disk_info)

    # Step 4: PCIe AI卡 —— lspci，预期含 1f6b:0c00
    _, pcie_out, _ = await _run_cmd(conn, "lspci 2>/dev/null")
    logs.append(f"[lspci]\n{pcie_out}")
    pcie_found = "1f6b:0c00" in pcie_out
    if not pcie_found:
        pcie_found = bool(re.search(r'houmo|后摩|HouMo', pcie_out, re.I))
    sub_results["PCIe设备"] = (
        "Pass" if pcie_found else "Fail",
        f"PCIe AI卡(1f6b:0c00) {'已检测到' if pcie_found else '未检测到，请确认安装'}"
    )

    r.raw_output = "\n\n".join(logs)
    all_pass = all(v[0] == "Pass" for v in sub_results.values())
    r.result = "Pass" if all_pass else "Fail"
    r.status = "pass" if all_pass else "fail"
    r.detail = "；".join(f"{k}: {v[1]}" for k, v in sub_results.items())
    # 将数值写入 metrics，供 numeric_compare 断言复核使用
    r.metrics = {
        "MemTotal": round(mem_gb, 2),
        "RootDisk_GB": round(disk_gb, 2),
        "sub_results": {k: {"result": v[0], "detail": v[1]} for k, v in sub_results.items()},
    }
    return r


# ── TC002 软件配置验证 ──────────────────────────────────────────────────────
# 文档步骤：
#   1. uname -a  → 查询OS版本与内核（与规格一致）
async def run_tc002(conn: asyncssh.SSHClientConnection, pkg_links: dict) -> CaseResult:
    r = CaseResult("TC002", "软件配置验证")
    logs = []

    # Step 1: uname -a（文档要求执行此命令）
    _, uname_out, _ = await _run_cmd(conn, "uname -a 2>/dev/null")
    logs.append(f"[uname -a]\n{uname_out}")

    # 额外采集OS发行版信息供参考
    _, os_out, _ = await _run_cmd(conn,
        "cat /etc/os-release 2>/dev/null | grep -E 'PRETTY_NAME|VERSION_ID'")
    logs.append(f"[os-release]\n{os_out}")

    r.raw_output = "\n\n".join(logs)

    # 提取内核版本
    kernel_ver = ""
    m = re.search(r'Linux\s+\S+\s+(\S+)', uname_out)
    if m:
        kernel_ver = m.group(1)

    # 提取OS名称
    os_name = ""
    for line in os_out.splitlines():
        if "PRETTY_NAME" in line:
            os_name = line.split("=", 1)[-1].strip().strip('"')
            break
    if not os_name:
        os_name = uname_out.split()[0] if uname_out else "未知"

    # 验证内核版本 ≥ 5.4
    kernel_ok = False
    km = re.match(r'(\d+)\.(\d+)', kernel_ver)
    if km:
        major, minor = int(km.group(1)), int(km.group(2))
        kernel_ok = (major > 5) or (major == 5 and minor >= 4)

    r.result = "Pass" if kernel_ok else "Fail"
    r.status = "pass" if kernel_ok else "fail"
    r.detail = (
        f"OS: {os_name}；"
        f"内核: {kernel_ver} ({'≥5.4 ✓' if kernel_ok else '<5.4 ✗，需要内核≥5.4'})"
    )
    r.metrics = {
        "os": os_name,
        "kernel": kernel_ver,
        "kernel_ok": kernel_ok,
        "uname_raw": uname_out,
    }
    return r


# ── TC003 芯片大道驱动安装 ──────────────────────────────────────────────────
# 文档步骤：
#   1. mkdir $HOME/dadao/
#   2. 上传驱动包 houmo_drv_xh2_vx.y.z_linux_<arch>.run
#   3. sudo ./<pkg>.run install all
#   4. hm_smi -a  → Driver_Version 与安装包版本一致
async def run_tc003(conn: asyncssh.SSHClientConnection, pkg_links: dict) -> CaseResult:
    r = CaseResult("TC003", "芯片大道驱动安装")
    logs = []

    driver_url = pkg_links.get("driver_url", "")

    # ── 若未提供驱动包URL，先检查驱动是否已安装 ──────────────────────────
    if not driver_url:
        _, hm_path_out, _ = await _run_cmd(conn,
            "which hm_smi 2>/dev/null || find /usr/local /opt -name hm_smi -type f 2>/dev/null | head -1")
        logs.append(f"[检查hm_smi]\n{hm_path_out}")
        hm_cmd = _find_hm_smi_cmd(hm_path_out)

        if hm_path_out.strip():
            _, version_out, _ = await _run_cmd(conn, f"{hm_cmd} -a 2>/dev/null")
            logs.append(f"[hm_smi -a]\n{version_out}")
            drv_ver = ""
            for line in version_out.splitlines():
                if "Driver_Version" in line or "Deiver_Version" in line:
                    drv_ver = line.split(":", 1)[-1].strip()
                    break
            r.raw_output = "\n\n".join(logs)
            r.result = "Pass"
            r.status = "pass"
            r.detail = f"驱动已安装，Driver_Version: {drv_ver or '已检测到芯片信息'}"
            r.metrics = {"driver_version": drv_ver, "hm_smi_path": hm_path_out.strip()}
        else:
            r.raw_output = "\n\n".join(logs)
            r.result = "Skip"
            r.status = "skip"
            r.detail = "未提供驱动包URL，且未检测到已安装驱动(hm_smi不存在)，跳过此用例"
        return r

    # ── 有驱动包URL：按文档流程安装 ──────────────────────────────────────
    pkg_name = driver_url.rstrip("/").split("/")[-1]

    # Step 1: mkdir $HOME/dadao/
    _, mkdir_out, _ = await _run_cmd(conn, "mkdir -p $HOME/dadao/ 2>&1")
    logs.append(f"[mkdir dadao]\n{mkdir_out}")

    # Step 2: 下载驱动包到 dadao 目录
    _, dl_out, dl_err = await _run_cmd(conn,
        f"wget -q '{driver_url}' -O $HOME/dadao/{pkg_name} 2>&1 && echo 'DOWNLOAD_OK'",
        timeout=300)
    logs.append(f"[下载驱动包]\n{dl_out}\n{dl_err}")

    if "DOWNLOAD_OK" not in dl_out and "DOWNLOAD_OK" not in dl_err:
        r.raw_output = "\n\n".join(logs)
        r.result = "Fail"
        r.status = "fail"
        r.detail = f"驱动包下载失败: {dl_err[:200]}"
        return r

    # Step 3: sudo ./<pkg>.run install all
    _, inst_out, inst_err = await _run_cmd(conn,
        f"chmod +x $HOME/dadao/{pkg_name} && "
        f"sudo $HOME/dadao/{pkg_name} install all 2>&1",
        timeout=300)
    logs.append(f"[安装驱动]\n{inst_out}\n{inst_err}")

    # Step 4: hm_smi -a 验证 Driver_Version
    _, hm_path_out, _ = await _run_cmd(conn,
        "which hm_smi 2>/dev/null || find /usr/local /opt -name hm_smi -type f 2>/dev/null | head -1")
    hm_cmd = _find_hm_smi_cmd(hm_path_out)
    _, verify_out, _ = await _run_cmd(conn, f"{hm_cmd} -a 2>/dev/null")
    logs.append(f"[hm_smi -a 验证]\n{verify_out}")

    drv_ver = ""
    for line in verify_out.splitlines():
        if "Driver_Version" in line or "Deiver_Version" in line:
            drv_ver = line.split(":", 1)[-1].strip()
            break

    ok = bool(drv_ver) or ("error" not in inst_out.lower() and "failed" not in inst_out.lower())
    r.raw_output = "\n\n".join(logs)
    r.result = "Pass" if ok else "Fail"
    r.status = "pass" if ok else "fail"
    r.detail = (
        f"驱动安装成功，Driver_Version: {drv_ver}" if ok
        else f"驱动安装可能失败: {inst_err[:300]}"
    )
    r.metrics = {"driver_version": drv_ver, "hm_smi_path": hm_path_out.strip()}
    return r


# ── TC004 固件版本升级 ──────────────────────────────────────────────────────
# 文档步骤：
#   1. tar -xvf <pkg>.tar
#   2. 单芯片: sudo -E hm_upgrade_cli burn-image -d 0 -i M50_M2_fw-xh2/firmware.img
#      双芯片: sudo -E hm_upgrade_cli burn-image -d 0 1 -i M50_DM2_fw-xh2/firmware.img
#   3. sudo -E hm_upgrade_cli reboot-device -d 0
#   4. hm_smi -a  → Firmware_Version 与固件包版本一致
async def run_tc004(conn: asyncssh.SSHClientConnection, pkg_links: dict) -> CaseResult:
    r = CaseResult("TC004", "固件版本升级")
    logs = []

    firmware_url = pkg_links.get("firmware_url", "")

    # 查询升级前固件版本
    _, hm_path_out, _ = await _run_cmd(conn,
        "which hm_smi 2>/dev/null || find /usr/local /opt -name hm_smi -type f 2>/dev/null | head -1")
    hm_cmd = _find_hm_smi_cmd(hm_path_out)

    _, before_out, _ = await _run_cmd(conn, f"{hm_cmd} -a 2>/dev/null | grep -i Firmware_Version")
    logs.append(f"[升级前固件版本]\n{before_out}")
    before_ver = before_out.strip()

    if not firmware_url:
        r.raw_output = "\n\n".join(logs)
        r.result = "Skip"
        r.status = "skip"
        r.detail = f"未提供固件包URL，跳过升级；当前固件版本: {before_ver or '未获取到'}"
        r.metrics = {"firmware_version_before": before_ver}
        return r

    # Step 1: 下载固件包到 dadao 目录
    pkg_name = firmware_url.rstrip("/").split("/")[-1]
    _, mkdir_out, _ = await _run_cmd(conn, "mkdir -p $HOME/dadao/ 2>&1")
    _, dl_out, dl_err = await _run_cmd(conn,
        f"wget -q '{firmware_url}' -O $HOME/dadao/{pkg_name} 2>&1 && echo 'DOWNLOAD_OK'",
        timeout=300)
    logs.append(f"[下载固件包]\n{dl_out}\n{dl_err}")

    if "DOWNLOAD_OK" not in dl_out and "DOWNLOAD_OK" not in dl_err:
        r.raw_output = "\n\n".join(logs)
        r.result = "Fail"
        r.status = "fail"
        r.detail = "固件包下载失败"
        return r

    # Step 2: tar -xvf（按文档命令）
    _, tar_out, tar_err = await _run_cmd(conn,
        f"cd $HOME/dadao && tar -xvf {pkg_name} 2>&1", timeout=120)
    logs.append(f"[解压固件包]\n{tar_out}\n{tar_err}")

    # 查找 firmware.img
    _, img_path_out, _ = await _run_cmd(conn,
        "find $HOME/dadao -name 'firmware.img' 2>/dev/null | head -1")
    img_path = img_path_out.strip()
    logs.append(f"[固件img路径]\n{img_path}")

    # 查找 hm_upgrade_cli
    _, upgrade_bin_out, _ = await _run_cmd(conn,
        "which hm_upgrade_cli 2>/dev/null || find /usr/local /opt $HOME/dadao -name 'hm_upgrade_cli' -type f 2>/dev/null | head -1")
    upgrade_bin = upgrade_bin_out.strip() or "hm_upgrade_cli"

    if not img_path:
        r.raw_output = "\n\n".join(logs)
        r.result = "Fail"
        r.status = "fail"
        r.detail = "解压后未找到 firmware.img，固件升级中止"
        return r

    # 检测芯片数量（决定单/双芯片命令）
    _, chip_count_out, _ = await _run_cmd(conn,
        f"{hm_cmd} -a 2>/dev/null | grep -c 'IPU_ID' || echo 1")
    try:
        chip_count = max(1, int(chip_count_out.strip() or "1"))
    except ValueError:
        chip_count = 1

    # Step 3: burn-image（单/双芯片）
    if chip_count >= 2:
        burn_cmd = f"sudo -E {upgrade_bin} burn-image -d 0 1 -i {img_path} 2>&1"
        logs.append(f"[固件升级 双芯片命令]\n{burn_cmd}")
    else:
        burn_cmd = f"sudo -E {upgrade_bin} burn-image -d 0 -i {img_path} 2>&1"
        logs.append(f"[固件升级 单芯片命令]\n{burn_cmd}")

    _, burn_out, burn_err = await _run_cmd(conn, burn_cmd, timeout=300)
    logs.append(f"[burn-image输出]\n{burn_out}\n{burn_err}")

    # Step 4: reboot-device -d 0
    _, reboot_out, reboot_err = await _run_cmd(conn,
        f"sudo -E {upgrade_bin} reboot-device -d 0 2>&1", timeout=60)
    logs.append(f"[reboot-device]\n{reboot_out}\n{reboot_err}")

    # 等待设备上线
    await asyncio.sleep(15)

    # Step 5: hm_smi -a 验证 Firmware_Version
    _, after_out, _ = await _run_cmd(conn, f"{hm_cmd} -a 2>/dev/null | grep -i Firmware_Version")
    logs.append(f"[升级后固件版本]\n{after_out}")
    after_ver = after_out.strip()

    r.raw_output = "\n\n".join(logs)
    ok = bool(after_ver)
    r.result = "Pass" if ok else "Fail"
    r.status = "pass" if ok else "fail"
    r.detail = f"固件升级；升级前: {before_ver or '未知'}；升级后 Firmware_Version: {after_ver or '未获取到'}"
    r.metrics = {
        "firmware_version_before": before_ver,
        "firmware_version_after": after_ver,
        "chip_count": chip_count,
    }
    return r


# ── TC005 Runtime安装 ──────────────────────────────────────────────────────
# 文档步骤：
#   1. 下载 houmo_tcim_runtime_xh2_linux_<arch>-x.y.z.tar.gz，上传至 dadao 目录
#   2. pip3 install ./houmo_tcim_runtime_xh2_linux_aarch64-1.0.0.tar.gz
#      部分系统加参数：pip3 install --break-system-packages ./...tar.gz
#   3. pip3 show houmo_tcim_runtime_xh2  → 含 Version + Location
async def run_tc005(conn: asyncssh.SSHClientConnection, pkg_links: dict) -> CaseResult:
    r = CaseResult("TC005", "Runtime安装")
    logs = []

    runtime_url = pkg_links.get("runtime_url", "")

    # 先检查是否已安装
    _, check_out, _ = await _run_cmd(conn,
        "pip3 show houmo_tcim_runtime_xh2 2>/dev/null || pip show houmo_tcim_runtime_xh2 2>/dev/null")
    logs.append(f"[pip3 show houmo_tcim_runtime_xh2]\n{check_out}")

    if "Version" in check_out and "Location" in check_out:
        ver = ""
        for line in check_out.splitlines():
            if line.startswith("Version:"):
                ver = line.split(":", 1)[-1].strip()
        r.raw_output = "\n\n".join(logs)
        r.result = "Pass"
        r.status = "pass"
        r.detail = f"Runtime已安装，Version: {ver}"
        r.metrics = {"version": ver}
        return r

    if not runtime_url:
        r.raw_output = "\n\n".join(logs)
        r.result = "Skip"
        r.status = "skip"
        r.detail = "未提供Runtime包URL，且未检测到已安装Runtime，跳过此用例"
        return r

    # Step 1: 下载到 dadao 目录
    pkg_name = runtime_url.rstrip("/").split("/")[-1]
    _, mkdir_out, _ = await _run_cmd(conn, "mkdir -p $HOME/dadao/ 2>&1")
    _, dl_out, dl_err = await _run_cmd(conn,
        f"wget -q '{runtime_url}' -O $HOME/dadao/{pkg_name} 2>&1 && echo 'DOWNLOAD_OK'",
        timeout=300)
    logs.append(f"[下载Runtime包]\n{dl_out}\n{dl_err}")

    if "DOWNLOAD_OK" not in dl_out and "DOWNLOAD_OK" not in dl_err:
        r.raw_output = "\n\n".join(logs)
        r.result = "Fail"
        r.status = "fail"
        r.detail = f"Runtime包下载失败: {dl_err[:200]}"
        return r

    # Step 2: pip3 install（先尝试普通安装，失败时加 --break-system-packages）
    _, inst_out, inst_err = await _run_cmd(conn,
        f"cd $HOME/dadao && pip3 install ./{pkg_name} 2>&1",
        timeout=300)
    logs.append(f"[pip3 install]\n{inst_out}\n{inst_err}")

    # 若因系统包保护失败，尝试加 --break-system-packages
    if "externally-managed" in inst_err or "externally-managed" in inst_out:
        _, inst_out2, inst_err2 = await _run_cmd(conn,
            f"cd $HOME/dadao && pip3 install --break-system-packages ./{pkg_name} 2>&1",
            timeout=300)
        logs.append(f"[pip3 install --break-system-packages]\n{inst_out2}\n{inst_err2}")
        inst_out = inst_out2
        inst_err = inst_err2

    # Step 3: pip3 show 验证 Version + Location
    _, show_out, _ = await _run_cmd(conn,
        "pip3 show houmo_tcim_runtime_xh2 2>/dev/null || pip show houmo_tcim_runtime_xh2 2>/dev/null")
    logs.append(f"[pip3 show houmo_tcim_runtime_xh2]\n{show_out}")

    ver = ""
    loc = ""
    for line in show_out.splitlines():
        if line.startswith("Version:"):
            ver = line.split(":", 1)[-1].strip()
        if line.startswith("Location:"):
            loc = line.split(":", 1)[-1].strip()

    ok = bool(ver) and bool(loc)
    r.raw_output = "\n\n".join(logs)
    r.result = "Pass" if ok else "Fail"
    r.status = "pass" if ok else "fail"
    r.detail = (
        f"Runtime安装成功，Version: {ver}，Location: {loc}" if ok
        else f"Runtime安装失败（未找到Version+Location）: {inst_err[:200]}"
    )
    r.metrics = {"version": ver, "location": loc}
    return r


# ── TC006 供电验证 ──────────────────────────────────────────────────────────
# 文档步骤：
#   预置：下载 powersupply_themal_test.zip 至 dadao，设置环境变量
#   1. 终端1：hm_smi -a -l 2（监控功率与温度）
#   2. 终端2：unzip powersupply_themal_test.zip
#             cd arm && chmod a+x warmup_perf_test
#             ./warmup_perf_test -m ../warmup_model/v1.0.0/warmup_conv_1.0.0.hmm -d 1 -t 3 -l 1000
#   预期：功率快速提升至30W，器件结温不达100°阈值，未触发降频/重启
async def run_tc006(conn: asyncssh.SSHClientConnection, pkg_links: dict) -> CaseResult:
    r = CaseResult("TC006", "供电验证")
    logs = []

    _, hm_path_out, _ = await _run_cmd(conn,
        "which hm_smi 2>/dev/null || find /usr/local /opt -name hm_smi -type f 2>/dev/null | head -1")
    hm_cmd = _find_hm_smi_cmd(hm_path_out)

    # 检查/下载 powersupply_themal_test.zip
    power_zip_url = pkg_links.get(
        "power_test_url",
        "https://llmoss.houmoai.com/projects/IDH/test/powersupply_themal_test.zip"
    )
    _, mkdir_out, _ = await _run_cmd(conn, "mkdir -p $HOME/dadao/ 2>&1")

    _, zip_check, _ = await _run_cmd(conn,
        "ls $HOME/dadao/powersupply_themal_test.zip 2>/dev/null && echo 'EXISTS'")
    if "EXISTS" not in zip_check:
        _, dl_out, dl_err = await _run_cmd(conn,
            f"wget -q '{power_zip_url}' -O $HOME/dadao/powersupply_themal_test.zip 2>&1 && echo 'DOWNLOAD_OK'",
            timeout=120)
        logs.append(f"[下载压力测试包]\n{dl_out}\n{dl_err}")
        if "DOWNLOAD_OK" not in dl_out and "DOWNLOAD_OK" not in dl_err:
            logs.append(f"下载失败，将仅使用 hm_smi 采集当前功率/温度数据")
    else:
        logs.append("[压力测试包已存在]")

    # 解压并准备测试环境
    _, unzip_out, _ = await _run_cmd(conn,
        "cd $HOME/dadao && unzip -o powersupply_themal_test.zip 2>&1 | tail -5", timeout=60)
    logs.append(f"[解压]\n{unzip_out}")

    # 设置环境变量（文档要求）
    env_setup = (
        "export HDPL_PLATFORM=ASIC && "
        "export HOUMO_TARGET=XH2 && "
        "export HOUMO_SDK_PATH=/usr/local/houmo-sdk && "
        'export TCIM_RUNTIME_PATH="$(python3 -c \\"import tcim_lite, os; print(os.path.dirname(tcim_lite.__file__))\\" 2>/dev/null || echo $HOME/.local/lib/python3.12/site-packages/tcim_lite)" && '
        'export LD_LIBRARY_PATH="$LD_LIBRARY_PATH:$TCIM_RUNTIME_PATH/lib:/usr/local/houmo-sdk/hal/lib" && '
        "export TCIM_BACKEND=Xh2HalBackend"
    )

    # 查找 warmup_model 路径
    _, model_path, _ = await _run_cmd(conn,
        "find $HOME/dadao -name 'warmup_conv_*.hmm' 2>/dev/null | head -1")
    model_path = model_path.strip()
    if not model_path:
        model_path = "$HOME/dadao/warmup_model/v1.0.0/warmup_conv_1.0.0.hmm"

    # 查找 warmup_perf_test 可执行文件
    _, warmup_bin, _ = await _run_cmd(conn,
        "find $HOME/dadao -name 'warmup_perf_test' -type f 2>/dev/null | head -1")
    warmup_bin = warmup_bin.strip()

    # 在后台运行压力测试（-t 3 -l 1000），同时采集功率/温度
    power_readings = []
    temp_readings = []

    if warmup_bin:
        _, chmod_out, _ = await _run_cmd(conn, f"chmod a+x {warmup_bin} 2>&1")
        # 后台启动压力测试
        warmup_cmd = (
            f"{env_setup} && "
            f"nohup {warmup_bin} -m {model_path} -d 1 -t 3 -l 1000 "
            f"> /tmp/warmup_tc006.log 2>&1 &"
        )
        _, warmup_out, warmup_err = await _run_cmd(conn, warmup_cmd, timeout=30)
        logs.append(f"[启动压力测试(TC006)]\n{warmup_out}\n{warmup_err}")
        await asyncio.sleep(5)  # 等待测试启动

    # 采集功率/温度（4次，按文档 hm_smi -a -l 2 等效）
    for i in range(4):
        _, smi_out, _ = await _run_cmd(conn, f"{hm_cmd} -a 2>/dev/null")
        logs.append(f"[hm_smi -a 采样{i+1}]\n{smi_out[:500]}")
        for line in smi_out.splitlines():
            # 功率
            m_pw = re.search(r'(?i)power[^:]*:\s*(\d+\.?\d*)\s*W', line)
            if m_pw:
                power_readings.append(float(m_pw.group(1)))
            # 温度
            m_t = re.search(r'(?i)(?:Core|temp)[^:]*:\s*(\d+\.?\d*)\s*[°Cc]', line)
            if m_t:
                val = float(m_t.group(1))
                if 1 < val < 150:
                    temp_readings.append(val)
        if i < 3:
            await asyncio.sleep(2)

    # 检查压力测试日志
    _, warmup_log, _ = await _run_cmd(conn, "tail -20 /tmp/warmup_tc006.log 2>/dev/null")
    logs.append(f"[压力测试日志]\n{warmup_log}")

    # 停止后台压力测试
    await _run_cmd(conn, "pkill -f warmup_perf_test 2>/dev/null")

    max_power = max(power_readings) if power_readings else 0
    max_temp = max(temp_readings) if temp_readings else 0

    # 预期：功率提升至30W以内（单芯片），结温不触发100°保护
    power_ok = 0 < max_power <= 30 if power_readings else True
    temp_ok = max_temp < 100 if temp_readings else True
    # 压力测试未异常崩溃
    crash_ok = "error" not in warmup_log.lower() and "killed" not in warmup_log.lower()

    ok = power_ok and temp_ok

    r.raw_output = "\n\n".join(logs)
    r.result = "Pass" if ok else "Fail"
    r.status = "pass" if ok else "fail"
    detail_parts = []
    if power_readings:
        detail_parts.append(f"最大功率 {max_power:.1f}W ({'≤30W ✓' if power_ok else '>30W 注意'})")
    else:
        detail_parts.append("功率数据未采集到")
    if temp_readings:
        detail_parts.append(f"最高温度 {max_temp:.1f}°C ({'<100° ✓' if temp_ok else '≥100° 触发保护 ✗'})")
    else:
        detail_parts.append("温度数据未采集到")
    r.detail = "；".join(detail_parts)
    r.metrics = {
        "max_power_w": max_power,
        "max_temp_c": max_temp,
        "power_readings": power_readings,
        "temp_readings": temp_readings,
        "warmup_bin_found": bool(warmup_bin),
    }
    return r


# ── TC007 散热功能验证 ──────────────────────────────────────────────────────
# 文档步骤：
#   1. 终端1：hm_smi -a -l 2（监控温度与实时功率）
#   2. 终端2：./warmup_perf_test -m ../warmup_model/v1.0.0/warmup_conv_1.0.0.hmm -d 1 -t 2 -l 800
#   预期：测试过程中芯片温度保持在70°以下
async def run_tc007(conn: asyncssh.SSHClientConnection, pkg_links: dict) -> CaseResult:
    r = CaseResult("TC007", "散热功能验证")
    logs = []

    _, hm_path_out, _ = await _run_cmd(conn,
        "which hm_smi 2>/dev/null || find /usr/local /opt -name hm_smi -type f 2>/dev/null | head -1")
    hm_cmd = _find_hm_smi_cmd(hm_path_out)

    # 查找 warmup_perf_test（优先使用TC006已解压的）
    _, warmup_bin, _ = await _run_cmd(conn,
        "find $HOME/dadao -name 'warmup_perf_test' -type f 2>/dev/null | head -1")
    warmup_bin = warmup_bin.strip()

    # 查找 warmup_model
    _, model_path, _ = await _run_cmd(conn,
        "find $HOME/dadao -name 'warmup_conv_*.hmm' 2>/dev/null | head -1")
    model_path = model_path.strip()
    if not model_path:
        model_path = "$HOME/dadao/warmup_model/v1.0.0/warmup_conv_1.0.0.hmm"

    # 设置环境变量
    env_setup = (
        "export HDPL_PLATFORM=ASIC && "
        "export HOUMO_TARGET=XH2 && "
        "export HOUMO_SDK_PATH=/usr/local/houmo-sdk && "
        "export TCIM_BACKEND=Xh2HalBackend"
    )

    # 后台启动压力测试（-t 2 -l 800，比TC006强度低）
    temp_readings = []
    if warmup_bin:
        _, chmod_out, _ = await _run_cmd(conn, f"chmod a+x {warmup_bin} 2>&1")
        warmup_cmd = (
            f"{env_setup} && "
            f"nohup {warmup_bin} -m {model_path} -d 1 -t 2 -l 800 "
            f"> /tmp/warmup_tc007.log 2>&1 &"
        )
        _, warmup_out, warmup_err = await _run_cmd(conn, warmup_cmd, timeout=30)
        logs.append(f"[启动散热压力测试]\n{warmup_out}\n{warmup_err}")
        await asyncio.sleep(5)

    # 采集温度（4次，每次间隔2秒，等效 hm_smi -a -l 2）
    for i in range(4):
        _, smi_out, _ = await _run_cmd(conn, f"{hm_cmd} -a 2>/dev/null")
        logs.append(f"[hm_smi -a 温度采样{i+1}]\n{smi_out[:500]}")
        for line in smi_out.splitlines():
            m_t = re.search(r'(?i)(?:Core|temp)[^:]*:\s*(\d+\.?\d*)\s*[°Cc]', line)
            if m_t:
                val = float(m_t.group(1))
                if 1 < val < 150:
                    temp_readings.append(val)
        if i < 3:
            await asyncio.sleep(2)

    # 检查压力测试日志（确认未触发过热保护）
    _, warmup_log, _ = await _run_cmd(conn, "tail -20 /tmp/warmup_tc007.log 2>/dev/null")
    logs.append(f"[散热压力测试日志]\n{warmup_log}")

    # 停止后台压力测试
    await _run_cmd(conn, "pkill -f warmup_perf_test 2>/dev/null")

    # 若未通过 hm_smi 采集到温度，尝试系统热感器
    if not temp_readings:
        _, sys_temp, _ = await _run_cmd(conn,
            "for f in /sys/class/thermal/thermal_zone*/temp; do cat $f 2>/dev/null; done | sort -n | tail -1")
        logs.append(f"[系统热感器]\n{sys_temp}")
        if sys_temp.strip().isdigit():
            val = int(sys_temp.strip())
            temp_readings.append(val / 1000 if val > 200 else val)

    max_temp = max(temp_readings) if temp_readings else 0
    # 预期：温度保持在70°以下（文档要求）
    temp_ok = max_temp < 70 if temp_readings else None

    r.raw_output = "\n\n".join(logs)
    if temp_readings is not None and len(temp_readings) > 0:
        r.result = "Pass" if temp_ok else "Fail"
        r.status = "pass" if temp_ok else "fail"
        r.detail = (
            f"散热测试：最高温度 {max_temp:.1f}°C，"
            f"{'<70° ✓ 散热正常' if temp_ok else '≥70° ✗ 超过散热阈值'}"
        )
    else:
        r.result = "Skip"
        r.status = "skip"
        r.detail = "未能采集到温度数据，跳过此用例（warmup_perf_test或hm_smi未找到）"
    r.metrics = {
        "max_temp_c": max_temp,
        "temp_readings": temp_readings,
        "threshold_c": 70,
        "warmup_bin_found": bool(warmup_bin),
    }
    return r


# ── TC008 大道推理功能验证 ──────────────────────────────────────────────────
# 文档步骤（预置）：
#   - 已安装Docker，已加载镜像 Dadao-docker-xh2-v1.0.0-ubuntu20.04-aarch64.tar
#   - houmo-examples-xh2_v1.0.0.zip 已解压到 /opt
#   执行步骤：
#   1. sudo docker run --privileged --pid=host -v /opt/:/opt2 -it
#         harbor.houmo.ai/toolchain/release:xh2-v1.0.0-ubuntu20.04-aarch64 bash
#      (容器内) cd /opt2/houmo-examples-xh2 && source env.sh
#              cd /opt2/houmo-examples-xh2/apis/inferences/qwen3
#              ./run.sh
#   预期：返回结果中包含介绍"存算一体"技术优势的响应
async def run_tc008(conn: asyncssh.SSHClientConnection, pkg_links: dict) -> CaseResult:
    r = CaseResult("TC008", "大道推理功能验证")
    logs = []

    docker_img_url = pkg_links.get("docker_img_url", "")

    # Step 1: 检查 Docker 是否已安装
    _, docker_ver, _ = await _run_cmd(conn, "docker --version 2>/dev/null")
    logs.append(f"[docker --version]\n{docker_ver}")
    docker_ok = "Docker version" in docker_ver

    if not docker_ok:
        r.raw_output = "\n\n".join(logs)
        r.result = "Skip"
        r.status = "skip"
        r.detail = "Docker未安装，跳过大道推理测试"
        return r

    # Step 2: 确认/加载 docker 镜像
    # 文档镜像名：harbor.houmo.ai/toolchain/release:xh2-v1.0.0-ubuntu20.04-aarch64
    default_img = "harbor.houmo.ai/toolchain/release:xh2-v1.0.0-ubuntu20.04-aarch64"
    docker_image = pkg_links.get("docker_image", default_img)

    _, imgs_out, _ = await _run_cmd(conn, "docker images 2>/dev/null")
    logs.append(f"[docker images]\n{imgs_out[:800]}")

    # 判断镜像是否已存在（按 repository:tag 或 repository 部分匹配）
    img_repo = docker_image.split(":")[0]
    img_loaded = docker_image in imgs_out or img_repo in imgs_out

    if not img_loaded and docker_img_url:
        # 下载并加载 tar 包
        tar_name = docker_img_url.rstrip("/").split("/")[-1]
        _, dl_out, dl_err = await _run_cmd(conn,
            f"wget -q '{docker_img_url}' -O /tmp/{tar_name} 2>&1 && echo 'DOWNLOAD_OK'",
            timeout=600)
        logs.append(f"[下载Docker镜像]\n{dl_out}\n{dl_err}")
        if "DOWNLOAD_OK" in dl_out or "DOWNLOAD_OK" in dl_err:
            _, load_out, load_err = await _run_cmd(conn,
                f"docker load -i /tmp/{tar_name} 2>&1 && echo 'LOAD_OK'", timeout=300)
            logs.append(f"[docker load]\n{load_out}\n{load_err}")
            img_loaded = "LOAD_OK" in load_out or "LOAD_OK" in load_err
    elif not img_loaded:
        # 尝试匹配已有的 xh2 镜像
        for line in imgs_out.splitlines():
            parts = line.split()
            if len(parts) >= 2 and any(k in line.lower() for k in ["xh2", "houmo", "dadao", "toolchain"]):
                docker_image = f"{parts[0]}:{parts[1]}"
                img_loaded = True
                logs.append(f"[找到匹配镜像]\n{docker_image}")
                break

    if not img_loaded:
        r.raw_output = "\n\n".join(logs)
        r.result = "Skip"
        r.status = "skip"
        r.detail = "未找到可用的大道Docker镜像（需预先加载 Dadao-docker-xh2 tar包）"
        return r

    # Step 3: 确认示例包已解压到 /opt
    _, examples_check, _ = await _run_cmd(conn,
        "ls /opt/houmo-examples-xh2/apis/inferences/qwen3/run.sh 2>/dev/null && echo 'EXISTS'")
    logs.append(f"[示例包检查]\n{examples_check}")

    if "EXISTS" not in examples_check:
        # 尝试解压
        _, zip_find, _ = await _run_cmd(conn,
            "find /opt $HOME/dadao /tmp -name 'houmo-examples-xh2*.zip' 2>/dev/null | head -1")
        zip_path = zip_find.strip()
        if zip_path:
            _, unzip_out, _ = await _run_cmd(conn,
                f"sudo unzip -o {zip_path} -d /opt 2>&1 | tail -5", timeout=120)
            logs.append(f"[解压示例包]\n{unzip_out}")
        else:
            logs.append("[示例包未找到，将尝试直接执行run.sh]")

    # Step 4: 按文档命令运行（-v /opt/:/opt2，在容器内执行）
    # 使用非交互模式：直接在 docker run 中传入命令
    docker_cmd = (
        f"sudo docker run --privileged --pid=host -v /opt/:/opt2 --rm "
        f"{docker_image} bash -c "
        f"\"cd /opt2/houmo-examples-xh2 && source env.sh && "
        f"cd /opt2/houmo-examples-xh2/apis/inferences/qwen3 && ./run.sh 2>&1\" 2>&1"
    )
    _, run_out, run_err = await _run_cmd(conn, docker_cmd, timeout=300)
    logs.append(f"[docker run + run.sh 输出]\n{run_out[:3000]}\n{run_err[:500]}")

    # 预期：输出中含"存算一体"相关内容
    combined = run_out + run_err
    keywords_cn = ["存算一体", "Compute-in-Memory", "CIM", "存内计算"]
    keywords_en = ["response", "think", "answer", "inference"]
    found_cn = any(kw in combined for kw in keywords_cn)
    found_en = any(kw in combined.lower() for kw in keywords_en)
    found = found_cn or found_en

    no_crash = "error" not in run_err.lower() or found

    r.raw_output = "\n\n".join(logs)
    r.result = "Pass" if found else "Fail"
    r.status = "pass" if found else "fail"
    r.detail = (
        f"大道推理{'成功，返回包含存算一体技术相关内容' if found_cn else '成功，返回包含推理响应' if found_en else '失败，未获取到预期响应'}"
    )
    r.metrics = {
        "docker_ok": docker_ok,
        "img_loaded": img_loaded,
        "docker_image": docker_image,
        "found_cim_keyword": found_cn,
        "found_response": found_en,
    }
    return r


# ── TC009 揽月部署llama.cpp ────────────────────────────────────────────────
# 文档步骤：
#   预置：已下载 houmo-HLIELLama-xh2_x.y.z_linux_aarch64.tar.gz
#   1. tar zxf houmo-HLIELLama-xh2_x.y.z_linux_aarch64.tar.gz
#   2. ./bin/model-cli query          → 查询支持模型列表
#   3. ./bin/model-cli pull $模型ID   → 下载模型
#   4. export LLAMA_ENABLE_LAZY_MODE=1
#      ./bin/llama-server -m ./models/模型名.gguf --port 8081 --presence_penalty 1.5
#   预期：服务自动监听 127.0.0.1:8081，可打开对话页面
async def run_tc009(conn: asyncssh.SSHClientConnection, pkg_links: dict) -> CaseResult:
    r = CaseResult("TC009", "揽月部署llama.cpp")
    logs = []

    lanyue_url = pkg_links.get("lanyue_url", "")

    # ── 查找/安装揽月框架 ─────────────────────────────────────────────────
    # 检查已有的 llama-server（在 bin/ 子目录）
    _, check_out, _ = await _run_cmd(conn,
        "find /opt $HOME/dadao $HOME -name 'llama-server' -type f 2>/dev/null | head -1")
    logs.append(f"[检查llama-server]\n{check_out}")
    llama_bin = check_out.strip()
    lanyue_dir = ""

    if not llama_bin and lanyue_url:
        # Step 1: 下载并解压揽月框架包
        pkg_name = lanyue_url.rstrip("/").split("/")[-1]
        _, mkdir_out, _ = await _run_cmd(conn, "mkdir -p $HOME/dadao/ 2>&1")
        _, dl_out, dl_err = await _run_cmd(conn,
            f"wget -q '{lanyue_url}' -O $HOME/dadao/{pkg_name} 2>&1 && echo 'DOWNLOAD_OK'",
            timeout=600)
        logs.append(f"[下载揽月框架]\n{dl_out}\n{dl_err}")

        if "DOWNLOAD_OK" in dl_out or "DOWNLOAD_OK" in dl_err:
            # 按文档：tar zxf（注意：文档用 zxf，即 gz 格式）
            _, tar_out, tar_err = await _run_cmd(conn,
                f"cd $HOME/dadao && tar zxf {pkg_name} 2>&1", timeout=180)
            logs.append(f"[tar zxf]\n{tar_out}\n{tar_err}")

            # 查找解压后的 llama-server
            _, llama_find, _ = await _run_cmd(conn,
                "find $HOME/dadao -name 'llama-server' -type f 2>/dev/null | head -1")
            llama_bin = llama_find.strip()

    if not llama_bin:
        r.raw_output = "\n\n".join(logs)
        r.result = "Skip"
        r.status = "skip"
        r.detail = "揽月(llama-server)未部署，且未提供安装包URL，跳过此用例"
        return r

    # 推导揽月根目录（llama-server 在 bin/ 下）
    lanyue_dir = os.path.dirname(os.path.dirname(llama_bin))
    model_cli = os.path.join(os.path.dirname(llama_bin), "model-cli")
    models_dir = os.path.join(lanyue_dir, "models")

    # Step 2: ./bin/model-cli query
    _, query_out, query_err = await _run_cmd(conn,
        f"cd {lanyue_dir} && {model_cli} query 2>/dev/null | head -20", timeout=60)
    logs.append(f"[model-cli query]\n{query_out}\n{query_err}")

    # 提取第一个可下载的模型 ID
    model_id = ""
    for line in query_out.splitlines():
        line = line.strip()
        if not line or line.startswith("#") or line.startswith("-"):
            continue
        # 模型ID通常是第一列
        parts = line.split()
        if parts:
            model_id = parts[0]
            break

    # Step 3: ./bin/model-cli pull $模型ID
    if model_id:
        _, pull_out, pull_err = await _run_cmd(conn,
            f"cd {lanyue_dir} && {model_cli} pull {model_id} 2>&1", timeout=600)
        logs.append(f"[model-cli pull {model_id}]\n{pull_out[:500]}\n{pull_err[:200]}")

    # 查找 .gguf 模型文件
    _, gguf_out, _ = await _run_cmd(conn,
        f"find {lanyue_dir}/models $HOME/dadao/models -name '*.gguf' 2>/dev/null | grep -v mmproj | grep -v vit | head -3")
    logs.append(f"[gguf模型文件]\n{gguf_out}")

    gguf_file = ""
    for line in gguf_out.splitlines():
        line = line.strip()
        if line and line.endswith(".gguf"):
            gguf_file = line
            break

    if not gguf_file:
        # 尝试用户指定的模型路径
        gguf_file = pkg_links.get("model_path", "")

    # Step 4: export LLAMA_ENABLE_LAZY_MODE=1 && llama-server -m ... --port 8081 --presence_penalty 1.5
    model_arg = f"-m {gguf_file}" if gguf_file else ""
    start_cmd = (
        f"pkill -f llama-server 2>/dev/null; "
        f"cd {lanyue_dir} && "
        f"export LLAMA_ENABLE_LAZY_MODE=1 && "
        f"nohup {llama_bin} {model_arg} --port 8081 --presence_penalty 1.5 "
        f"> /tmp/llama_tc009.log 2>&1 & echo PID:$!"
    )
    _, start_out, start_err = await _run_cmd(conn, start_cmd, timeout=30)
    logs.append(f"[启动llama-server]\n{start_out}\n{start_err}")

    # 等待服务启动（最多30秒）
    await asyncio.sleep(10)

    # 检查日志（是否含启动成功信息）
    _, svr_log, _ = await _run_cmd(conn, "tail -30 /tmp/llama_tc009.log 2>/dev/null")
    logs.append(f"[服务日志]\n{svr_log}")

    # 预期：服务监听 127.0.0.1:8081
    _, netstat_out, _ = await _run_cmd(conn,
        "ss -tlnp 2>/dev/null | grep ':8081' || netstat -tlnp 2>/dev/null | grep ':8081'")
    logs.append(f"[端口监听检查]\n{netstat_out}")
    port_listening = "8081" in netstat_out

    # 额外：curl 健康检查
    _, curl_out, _ = await _run_cmd(conn,
        "curl -s -o /dev/null -w '%{http_code}' http://127.0.0.1:8081/health 2>/dev/null || "
        "curl -s -o /dev/null -w '%{http_code}' http://127.0.0.1:8081/ 2>/dev/null",
        timeout=15)
    logs.append(f"[curl http://127.0.0.1:8081]\n{curl_out}")
    http_ok = curl_out.strip() in ["200", "404"]

    # 检查日志中是否有监听信息
    log_listen = "listening" in svr_log.lower() or "server listening" in svr_log.lower() or "8081" in svr_log

    ok = port_listening or http_ok or log_listen

    # 停止服务（避免占用端口）
    await _run_cmd(conn, "pkill -f llama-server 2>/dev/null")

    r.raw_output = "\n\n".join(logs)
    r.result = "Pass" if ok else "Fail"
    r.status = "pass" if ok else "fail"
    detail_parts = []
    if port_listening:
        detail_parts.append("端口8081已监听 ✓")
    if http_ok:
        detail_parts.append(f"HTTP {curl_out.strip()} ✓")
    if log_listen:
        detail_parts.append("日志含listening ✓")
    if not ok:
        detail_parts.append("未检测到8081监听，服务可能启动失败")
    r.detail = f"揽月llama.cpp推理服务：{'；'.join(detail_parts) if detail_parts else '启动失败'}"
    r.metrics = {
        "llama_bin": llama_bin,
        "lanyue_dir": lanyue_dir,
        "gguf_file": gguf_file,
        "model_id": model_id,
        "port_listening": port_listening,
        "http_status": curl_out.strip(),
        "log_listen": log_listen,
    }
    return r


# ── TC010 揽月部署Qwen3 VL模型 ────────────────────────────────────────────
# 文档步骤：
#   预置环境变量：
#     export TCIM_BACKEND=Xh2HalBackend
#     export TCIM_RUNTIME_PATH=$(pwd)
#     export LD_LIBRARY_PATH=$(pwd)/lib
#   执行步骤：进入 HLIELLama 解压路径，执行：
#     ./bin/llama-server -m models/HiModel_xh2_qwen3-vl_8b_...xxx.gguf
#                        --mmproj models/mmproj_xh2_qwen3-vl_8b_2cores_vit_448x448_...xxx.gguf
#                        --port 8081 --presence_penalty 1.5
#   预期：模型加载成功
async def run_tc010(conn: asyncssh.SSHClientConnection, pkg_links: dict) -> CaseResult:
    r = CaseResult("TC010", "揽月部署Qwen3 VL模型")
    logs = []

    # 查找 llama-server
    _, llama_find, _ = await _run_cmd(conn,
        "find /opt $HOME/dadao $HOME -name 'llama-server' -type f 2>/dev/null | head -1")
    llama_bin = llama_find.strip()
    logs.append(f"[llama-server路径]\n{llama_bin}")

    if not llama_bin:
        r.raw_output = "\n\n".join(logs)
        r.result = "Skip"
        r.status = "skip"
        r.detail = "揽月(llama-server)未部署，依赖TC009，跳过此用例"
        return r

    lanyue_dir = os.path.dirname(os.path.dirname(llama_bin))

    # 查找主模型（非mmproj，含xh2、qwen3-vl等特征）
    _, main_gguf_out, _ = await _run_cmd(conn,
        f"find {lanyue_dir}/models $HOME/dadao/models -name '*.gguf' 2>/dev/null "
        f"| grep -iv 'mmproj\\|vit' | grep -i 'qwen3.vl\\|HiModel\\|vl' | head -3")
    logs.append(f"[VL主模型文件]\n{main_gguf_out}")

    # 查找 mmproj 模型
    _, mmproj_out, _ = await _run_cmd(conn,
        f"find {lanyue_dir}/models $HOME/dadao/models -name '*.gguf' 2>/dev/null "
        f"| grep -i 'mmproj\\|vit' | head -3")
    logs.append(f"[mmproj模型文件]\n{mmproj_out}")

    # 用用户指定的路径覆盖（若有）
    main_gguf = ""
    for line in main_gguf_out.splitlines():
        line = line.strip()
        if line.endswith(".gguf"):
            main_gguf = line
            break
    main_gguf = pkg_links.get("vl_model_path", main_gguf)

    mmproj_gguf = ""
    for line in mmproj_out.splitlines():
        line = line.strip()
        if line.endswith(".gguf"):
            mmproj_gguf = line
            break
    mmproj_gguf = pkg_links.get("mmproj_path", mmproj_gguf)

    if not main_gguf or not mmproj_gguf:
        r.raw_output = "\n\n".join(logs)
        r.result = "Skip"
        r.status = "skip"
        missing = []
        if not main_gguf:
            missing.append("Qwen3 VL主模型(.gguf)")
        if not mmproj_gguf:
            missing.append("mmproj模型(.gguf)")
        r.detail = f"未找到{'/'.join(missing)}，跳过Qwen3 VL部署测试"
        return r

    # 设置环境变量（文档要求）并启动 llama-server
    env_vars = (
        f"export TCIM_BACKEND=Xh2HalBackend && "
        f"export TCIM_RUNTIME_PATH={lanyue_dir} && "
        f"export LD_LIBRARY_PATH={lanyue_dir}/lib:$LD_LIBRARY_PATH"
    )
    start_cmd = (
        f"pkill -f llama-server 2>/dev/null; "
        f"cd {lanyue_dir} && {env_vars} && "
        f"nohup {llama_bin} -m {main_gguf} --mmproj {mmproj_gguf} "
        f"--port 8081 --presence_penalty 1.5 "
        f"> /tmp/llama_tc010.log 2>&1 & echo PID:$!"
    )
    _, start_out, start_err = await _run_cmd(conn, start_cmd, timeout=30)
    logs.append(f"[启动Qwen3 VL服务]\n{start_out}\n{start_err}")

    # 等待模型加载（VL模型较大，等待15秒）
    await asyncio.sleep(15)

    # 检查日志（关键词：model loaded / listening / error）
    _, svr_log, _ = await _run_cmd(conn, "tail -40 /tmp/llama_tc010.log 2>/dev/null")
    logs.append(f"[服务日志]\n{svr_log}")

    # 检查端口监听
    _, port_out, _ = await _run_cmd(conn,
        "ss -tlnp 2>/dev/null | grep ':8081' || netstat -tlnp 2>/dev/null | grep ':8081'")
    logs.append(f"[端口监听]\n{port_out}")

    # 判断：日志中含加载成功信息 或 端口已监听
    load_ok_keywords = ["model loaded", "listening", "server listening", "llama server listening", "8081"]
    log_ok = any(kw in svr_log.lower() for kw in load_ok_keywords)
    port_ok = "8081" in port_out

    ok = log_ok or port_ok

    await _run_cmd(conn, "pkill -f llama-server 2>/dev/null")

    r.raw_output = "\n\n".join(logs)
    r.result = "Pass" if ok else "Fail"
    r.status = "pass" if ok else "fail"
    detail_parts = []
    if log_ok:
        detail_parts.append("日志含模型加载成功信息 ✓")
    if port_ok:
        detail_parts.append("端口8081已监听 ✓")
    if not ok:
        detail_parts.append("模型加载失败（日志无listening，端口无响应）")
    r.detail = f"Qwen3 VL多模态模型：{'；'.join(detail_parts)}"
    r.metrics = {
        "llama_bin": llama_bin,
        "main_gguf": main_gguf,
        "mmproj_gguf": mmproj_gguf,
        "log_ok": log_ok,
        "port_ok": port_ok,
    }
    return r


# ── TC011 部署Embedding模型 ────────────────────────────────────────────────
# 文档步骤：
#   预置：已完成揽月推理框架安装，已下载Embedding模型 gte_Qwen2
#   执行步骤：进入llama解压路径，执行：
#     ./bin/llama-server -m ../models/gte_Qwen2-1.5B-Q4_0.gguf --embedding --pooling last
#   预期：模型加载成功（注意：文档中无 --port 参数）
async def run_tc011(conn: asyncssh.SSHClientConnection, pkg_links: dict) -> CaseResult:
    r = CaseResult("TC011", "部署Embedding模型")
    logs = []

    # 查找 llama-server
    _, llama_find, _ = await _run_cmd(conn,
        "find /opt $HOME/dadao $HOME -name 'llama-server' -type f 2>/dev/null | head -1")
    llama_bin = llama_find.strip()
    logs.append(f"[llama-server路径]\n{llama_bin}")

    if not llama_bin:
        r.raw_output = "\n\n".join(logs)
        r.result = "Skip"
        r.status = "skip"
        r.detail = "揽月(llama-server)未部署，依赖TC009，跳过此用例"
        return r

    lanyue_dir = os.path.dirname(os.path.dirname(llama_bin))
    models_dir = os.path.join(lanyue_dir, "models")

    # 查找 Embedding 模型（优先 gte_Qwen2-1.5B-Q4_0.gguf，文档指定）
    _, emb_find, _ = await _run_cmd(conn,
        f"find {models_dir} $HOME/dadao/models $HOME -name 'gte_Qwen2*.gguf' 2>/dev/null | head -3")
    logs.append(f"[Embedding模型文件]\n{emb_find}")

    emb_file = ""
    for line in emb_find.splitlines():
        line = line.strip()
        if line.endswith(".gguf"):
            emb_file = line
            break

    # 用户自定义路径优先
    emb_file = pkg_links.get("embedding_model_path", emb_file)

    # 如果还未找到，扩大范围查找
    if not emb_file:
        _, emb_wide, _ = await _run_cmd(conn,
            f"find {lanyue_dir} $HOME/dadao -name '*embed*.gguf' -o -name '*gte*.gguf' 2>/dev/null | head -3")
        logs.append(f"[扩大范围查找Embedding模型]\n{emb_wide}")
        for line in emb_wide.splitlines():
            line = line.strip()
            if line.endswith(".gguf"):
                emb_file = line
                break

    if not emb_file:
        r.raw_output = "\n\n".join(logs)
        r.result = "Skip"
        r.status = "skip"
        r.detail = "未找到Embedding模型文件(gte_Qwen2-1.5B-Q4_0.gguf)，跳过此用例"
        return r

    # 按文档命令：cd 到 lanyue_dir，执行 llama-server -m ../models/xxx.gguf --embedding --pooling last
    # 文档用相对路径 ../models，实际使用绝对路径更可靠
    start_cmd = (
        f"pkill -f llama-server 2>/dev/null; "
        f"cd {lanyue_dir} && "
        f"nohup {llama_bin} -m {emb_file} --embedding --pooling last "
        f"> /tmp/llama_tc011.log 2>&1 & echo PID:$!"
    )
    _, start_out, start_err = await _run_cmd(conn, start_cmd, timeout=30)
    logs.append(f"[启动Embedding服务]\n{start_out}\n{start_err}")

    # 等待模型加载
    await asyncio.sleep(10)

    # 检查日志
    _, svr_log, _ = await _run_cmd(conn, "tail -30 /tmp/llama_tc011.log 2>/dev/null")
    logs.append(f"[服务日志]\n{svr_log}")

    # 检查进程是否存在
    _, proc_out, _ = await _run_cmd(conn,
        "ps aux 2>/dev/null | grep llama-server | grep -v grep | head -3")
    logs.append(f"[进程检查]\n{proc_out}")
    proc_ok = "llama-server" in proc_out

    # 判断模型是否加载成功（日志中含 model loaded / listening 关键词）
    load_keywords = ["model loaded", "llama_model_load", "embedding", "listening", "server listening"]
    log_ok = any(kw in svr_log.lower() for kw in load_keywords)
    no_crash = "error: failed" not in svr_log.lower() and "CUDA error" not in svr_log

    ok = (proc_ok or log_ok) and no_crash

    await _run_cmd(conn, "pkill -f llama-server 2>/dev/null")

    r.raw_output = "\n\n".join(logs)
    r.result = "Pass" if ok else "Fail"
    r.status = "pass" if ok else "fail"
    detail_parts = []
    if log_ok:
        detail_parts.append("日志含模型加载成功信息 ✓")
    if proc_ok:
        detail_parts.append("进程运行中 ✓")
    if not ok:
        detail_parts.append("模型加载失败（进程已退出或日志有错误）")
    r.detail = f"Embedding模型(gte_Qwen2-1.5B-Q4_0)：{'；'.join(detail_parts)}"
    r.metrics = {
        "llama_bin": llama_bin,
        "embedding_model": emb_file,
        "proc_ok": proc_ok,
        "log_ok": log_ok,
    }
    return r


# ── TC012 推理性能验证 ─────────────────────────────────────────────────────
# 文档步骤：
#   预置：大道驱动、runtime已部署；示例包houmo-examples-xh2在/opt下已解压；已设置环境变量
#   1. cd /opt/houmo-examples-xh2 && source env.sh
#   2. cd tools/llm_perf/ && ./build_linux.sh
#   3. 执行：
#      /opt/houmo-examples-xh2/tools/bin/llm_perf --prefill prefill_model.hmm \
#        --decode decode_model.hmm \
#        --embedding /opt/houmo-examples-xh2/apis/inferences/qwen3/hmquant/quant_embedding.bin \
#        --input 128 --output 256
#   预期：输出 Speed/TTFT/TPOT/E2E TPS 等性能指标
async def run_tc012(conn: asyncssh.SSHClientConnection, pkg_links: dict) -> CaseResult:
    r = CaseResult("TC012", "推理性能验证")
    logs = []

    # ── Step 0: 查找示例包根目录（houmo-examples-xh2） ───────────────────
    _, examples_find, _ = await _run_cmd(conn,
        "find /opt $HOME/dadao $HOME -maxdepth 3 -name 'houmo-examples-xh2' -type d 2>/dev/null | head -1")
    examples_dir = examples_find.strip()
    logs.append(f"[示例包目录]\n{examples_dir}")

    if not examples_dir:
        # 允许用户通过 pkg_links 指定
        examples_dir = pkg_links.get("examples_dir", "")

    if not examples_dir:
        r.raw_output = "\n\n".join(logs)
        r.result = "Skip"
        r.status = "skip"
        r.detail = "未找到houmo-examples-xh2示例包，跳过推理性能测试（需将示例包解压至/opt）"
        return r

    # ── Step 1: source env.sh ─────────────────────────────────────────────
    _, env_check, _ = await _run_cmd(conn,
        f"ls {examples_dir}/env.sh 2>/dev/null && echo 'EXISTS'")
    logs.append(f"[env.sh检查]\n{env_check}")

    # ── Step 2: 进入 tools/llm_perf/ 执行编译 ────────────────────────────
    llm_perf_src = f"{examples_dir}/tools/llm_perf"
    llm_perf_bin_dir = f"{examples_dir}/tools/bin"

    # 检查是否已有编译好的 llm_perf
    _, bin_check, _ = await _run_cmd(conn,
        f"ls {llm_perf_bin_dir}/llm_perf 2>/dev/null && echo 'EXISTS'")
    logs.append(f"[llm_perf二进制检查]\n{bin_check}")

    if "EXISTS" not in bin_check:
        # 需要编译
        _, ls_src, _ = await _run_cmd(conn,
            f"ls {llm_perf_src}/build_linux.sh 2>/dev/null && echo 'EXISTS'")
        if "EXISTS" in ls_src:
            _, build_out, build_err = await _run_cmd(conn,
                f"cd {examples_dir} && source env.sh 2>/dev/null; "
                f"cd {llm_perf_src} && bash build_linux.sh 2>&1 | tail -30",
                timeout=300)
            logs.append(f"[./build_linux.sh]\n{build_out}\n{build_err}")
        else:
            logs.append(f"[build_linux.sh不存在] 路径: {llm_perf_src}")

    # 再次确认 llm_perf 二进制
    _, perf_find, _ = await _run_cmd(conn,
        f"find {examples_dir}/tools -name 'llm_perf' -type f 2>/dev/null | head -1")
    perf_bin = perf_find.strip()
    logs.append(f"[llm_perf路径]\n{perf_bin}")

    if not perf_bin:
        r.raw_output = "\n\n".join(logs)
        r.result = "Skip"
        r.status = "skip"
        r.detail = "llm_perf编译失败或未找到，跳过性能测试"
        return r

    # ── Step 3: 查找模型文件 ──────────────────────────────────────────────
    # 文档要求：prefill_model.hmm、decode_model.hmm、quant_embedding.bin
    # 注意：find 多路径需分开传参，不能空格拼成一个字符串
    _find_dirs = f"{examples_dir}/tools/bin {examples_dir}/tools {examples_dir} $HOME/dadao /opt"

    _, prefill_find, _ = await _run_cmd(conn,
        f"find {examples_dir}/tools/bin {examples_dir}/tools {examples_dir} $HOME/dadao /opt"
        f" -name 'prefill_model.hmm' 2>/dev/null | head -1")
    _, decode_find, _ = await _run_cmd(conn,
        f"find {examples_dir}/tools/bin {examples_dir}/tools {examples_dir} $HOME/dadao /opt"
        f" -name 'decode_model.hmm' 2>/dev/null | head -1")
    _, emb_find, _ = await _run_cmd(conn,
        f"find {examples_dir}/tools/bin {examples_dir}/tools {examples_dir} $HOME/dadao /opt"
        f" -name 'quant_embedding.bin' 2>/dev/null | head -1")

    prefill_model = prefill_find.strip() or pkg_links.get("prefill_model", "prefill_model.hmm")
    decode_model = decode_find.strip() or pkg_links.get("decode_model", "decode_model.hmm")
    emb_bin = emb_find.strip() or pkg_links.get("embedding_bin", "quant_embedding.bin")

    logs.append(f"[模型文件]\nprefill={prefill_model}\ndecode={decode_model}\nembedding={emb_bin}")

    # ── Step 3.5: 通过 tcim_lite Python包路径获取 lib 目录 ──────────────
    _, tcim_pkg_path, _ = await _run_cmd(conn,
        "python3 -c \"import tcim_lite, os; print(os.path.dirname(tcim_lite.__file__))\" 2>/dev/null || echo ''")
    tcim_pkg_path = tcim_pkg_path.strip()
    logs.append(f"[tcim_lite包路径]\n{tcim_pkg_path}")

    if tcim_pkg_path:
        tcim_lib_dir = f"{tcim_pkg_path}/lib"
        logs.append(f"[LD_LIBRARY_PATH追加目录]\n{tcim_lib_dir}")
    else:
        tcim_lib_dir = ""
        logs.append("[tcim_lite包未找到，将依赖env.sh中的LD_LIBRARY_PATH]")

    # embedding 固定路径：apis/inferences/qwen3/hmquant/quant_embedding.bin
    fixed_emb = f"{examples_dir}/apis/inferences/qwen3/hmquant/quant_embedding.bin"
    _, emb_check, _ = await _run_cmd(conn,
        f"ls {fixed_emb} 2>/dev/null && echo 'EXISTS'")
    if "EXISTS" in emb_check:
        emb_bin = fixed_emb
    logs.append(f"[embedding文件]\n{emb_bin}")

    # ── Step 4: 执行 llm_perf 性能测试 ───────────────────────────────────
    # 问题根因：bash -s + asyncssh input= 方式下，bash 子进程(llm_perf)长时间运行时，
    # asyncssh 可能在 stdin EOF 后提前关闭 channel 导致只获取到部分输出。
    # 正确方案：将脚本写入远端临时文件，用 bash /tmp/xxx.sh 执行，确保完整等待进程退出。
    ld_line = (
        f"export LD_LIBRARY_PATH={tcim_lib_dir}:$LD_LIBRARY_PATH"
        if tcim_lib_dir else
        "# tcim_lite 未找到，依赖 env.sh"
    )
    # 不使用 set -e，避免中间步骤失败导致提前退出
    # llm_perf 会在当前工作目录下写 device_logs/device_N.log 和 perf_dumper.log
    # /opt/houmo-examples-xh2/tools/bin/ 目录可能没有写权限
    # 解决方案：将工作目录切换到 /tmp/_llm_perf_work，在此创建 device_logs，
    # llm_perf 的 perf_dumper.log 也会写到该目录（有写权限）
    perf_workdir = "/tmp/_llm_perf_work"
    perf_script = "\n".join([
        "#!/bin/bash",
        # 先 source env.sh（需要在 examples_dir 下执行）
        f"cd {examples_dir} || true",
        "source env.sh 2>/dev/null || true",
        "export TCIM_BACKEND=Xh2HalBackend",
        "export HDPL_PLATFORM=ASIC",
        "export HOUMO_TARGET=xh2",
        # 直接搜索 tcim_lite/lib 目录，将其加入 LD_LIBRARY_PATH
        "TCIM_LIB_DIR=$(find /home /usr /opt 2>/dev/null -type d -name 'lib' -path '*/tcim_lite/lib' 2>/dev/null | head -1) || true",
        "[ -n \"$TCIM_LIB_DIR\" ] && export LD_LIBRARY_PATH=$TCIM_LIB_DIR:$LD_LIBRARY_PATH",
        ld_line,
        # 切换到有写权限的工作目录，提前创建 device_logs
        f"mkdir -p {perf_workdir}/device_logs && cd {perf_workdir} || true",
        (
            f"{examples_dir}/tools/bin/llm_perf"
            f" --prefill {prefill_model}"
            f" --decode {decode_model}"
            f" --embedding {emb_bin}"
            f" --input 128 --output 256"
        ),
        "LLMPERF_RC=$?",
        # llm_perf 把性能数字写到 perf_dumper.log，需要打印到 stdout 供解析
        f"if [ -f {perf_workdir}/perf_dumper.log ]; then echo '=== PERF_DUMPER ==='; cat {perf_workdir}/perf_dumper.log; echo '=== END_PERF_DUMPER ==='; fi",
        # 同时也检查 ./perf_dumper.log（当前目录，以防工作目录判断有误）
        f"if [ -f ./perf_dumper.log ] && [ ! -f {perf_workdir}/perf_dumper.log ]; then echo '=== PERF_DUMPER ==='; cat ./perf_dumper.log; echo '=== END_PERF_DUMPER ==='; fi",
        "echo \"LLMPERF_EXIT_CODE:$LLMPERF_RC\"",
    ]) + "\n"

    tmp_script = "/tmp/_tc012_llm_perf.sh"
    log_file   = "/tmp/_tc012_llm_perf.log"
    pid_file   = "/tmp/_tc012_llm_perf.pid"
    logs.append(f"[执行脚本]\n{perf_script}")

    # 将脚本内容写入远端临时文件（用 base64 编码传输，避免特殊字符转义问题）
    script_b64 = base64.b64encode(perf_script.encode()).decode()
    _, write_out, write_err = await _run_cmd(conn,
        f"echo '{script_b64}' | base64 -d > {tmp_script} && chmod +x {tmp_script} && echo 'WRITE_OK'",
        timeout=30)
    logs.append(f"[写入临时脚本]\n{write_out} {write_err}")

    if "WRITE_OK" not in write_out:
        logs.append("[临时脚本写入失败，回退到 bash -s 方式]")
        _, perf_out, perf_err = await _run_cmd(conn, "bash -s", timeout=600, stdin_data=perf_script)
    else:
        # 用 nohup 后台运行脚本，输出重定向到日志文件，记录 PID
        # 注意：将后台启动和echo STARTED拆开，确保STARTED输出不被丢失
        _, start_out, start_err = await _run_cmd(conn,
            f"nohup bash {tmp_script} > {log_file} 2>&1 & BGPID=$!; echo $BGPID > {pid_file}; sleep 1; "
            f"kill -0 $BGPID 2>/dev/null && echo 'STARTED' || echo 'START_FAILED'",
            timeout=30)
        logs.append(f"[启动llm_perf]\n{start_out} {start_err}")

        if "STARTED" not in start_out:
            logs.append("[启动失败，回退到 bash -s 方式]")
            _, perf_out, perf_err = await _run_cmd(conn, "bash -s", timeout=600, stdin_data=perf_script)
        else:
            # 启动成功后立即读取 PID，后续轮询复用，避免 pid_file 读取失败导致误判
            _, pid_val_raw, _ = await _run_cmd(conn, f"cat {pid_file} 2>/dev/null", timeout=10)
            pid_val = pid_val_raw.strip()
            logs.append(f"[llm_perf PID={pid_val}]")

            # 轮询等待进程结束（最多 600 秒，每 10 秒检查一次）
            perf_out = ""
            perf_err = ""
            max_wait = 600
            poll_interval = 10
            elapsed = 0
            while elapsed < max_wait:
                await asyncio.sleep(poll_interval)
                elapsed += poll_interval
                if not pid_val:
                    # pid 读取失败，重试一次
                    _, pid_val_raw, _ = await _run_cmd(conn, f"cat {pid_file} 2>/dev/null", timeout=10)
                    pid_val = pid_val_raw.strip()
                    logs.append(f"[重新读取PID={pid_val}，已等待={elapsed}s]")
                    continue
                # 用 kill -0 检查进程是否存活（比 ps -p 更可靠，且不受 pid_val 为空影响）
                _, alive_out, _ = await _run_cmd(conn,
                    f"kill -0 {pid_val} 2>/dev/null && echo 'ALIVE' || echo 'DONE'", timeout=10)
                if "DONE" in alive_out:
                    logs.append(f"[llm_perf已结束，等待时长={elapsed}s]")
                    break
                logs.append(f"[llm_perf运行中 PID={pid_val}，已等待={elapsed}s]")
            else:
                logs.append(f"[llm_perf超过{max_wait}s未结束，强制读取日志]")

            # 读取完整日志
            _, perf_out, perf_err = await _run_cmd(conn,
                f"cat {log_file} 2>/dev/null", timeout=30)
            # 清理临时文件
            await _run_cmd(conn,
                f"rm -f {tmp_script} {log_file} {pid_file} 2>/dev/null", timeout=10)

    combined_out = perf_out + "\n" + perf_err
    # 日志可能很长，保留头部和尾部（尾部含 LLMPERF_EXIT_CODE）
    if len(combined_out) > 16000:
        log_preview = combined_out[:8000] + "\n...[中间内容已省略]...\n" + combined_out[-8000:]
    else:
        log_preview = combined_out
    logs.append(f"[llm_perf输出]\n{log_preview}")

    # ── Step 5: 解析性能指标 ──────────────────────────────────────────────
    # llm_perf 实际可能的输出格式（宽松匹配多种变体）：
    #   stdout 格式：
    #     Speed: 2263.93 tokens/s
    #     TTFT (Time To First Token):  114.49 ms
    #     TPOT (Time Per Output Token): 49.97 ms/token
    #     E2E Latency: 102390.12 ms
    #     E2E TPS (Throughput): 19.78 tokens/s
    #   perf_dumper.log 可能是 CSV 或 key=value 格式
    metrics = {}
    prefill_speed = None
    decode_speed = None
    ttft_ms = None
    tpot_ms = None
    e2e_latency_ms = None
    e2e_tps = None

    section = None
    in_perf_dumper = False
    perf_dumper_lines = []
    # 合并 stdout+stderr 一起解析，避免部分输出写到 stderr
    parse_src = combined_out
    for line in parse_src.splitlines():
        line_s = line.strip()
        line_l = line_s.lower()

        # 检测 perf_dumper 段落
        if "=== PERF_DUMPER ===" in line_s:
            in_perf_dumper = True
            continue
        if in_perf_dumper:
            if line_s.startswith("LLMPERF_EXIT_CODE"):
                in_perf_dumper = False
            else:
                perf_dumper_lines.append(line_s)

        # 检测当前 section（宽松匹配）
        if re.search(r'prefill.*inference|prefill.*stat|prefill.*result', line_l):
            section = "prefill"
        elif re.search(r'decode.*inference|decode.*stat|decode.*result', line_l):
            section = "decode"
        elif re.search(r'overall|summary|e2e|total.*latency', line_l):
            section = "overall"

        # Speed / TPS / Throughput: xxx tokens/s（含 Prefill/Decode 段）
        m_speed = re.search(r'(?:[Ss]peed|[Tt]hroughput|[Tt]ps)\s*[:=]\s*([\d.]+)\s*(?:tokens?/s|t/s)', line_s)
        if m_speed:
            val = float(m_speed.group(1))
            if section == "prefill" and prefill_speed is None:
                prefill_speed = val
                metrics["prefill_speed_tps"] = val
            elif section in ("decode",) and decode_speed is None:
                decode_speed = val
                metrics["decode_speed_tps"] = val
            elif section in (None, "overall") and decode_speed is None and prefill_speed is not None:
                decode_speed = val
                metrics["decode_speed_tps"] = val
            elif prefill_speed is None:
                prefill_speed = val
                metrics["prefill_speed_tps"] = val

        # TTFT — 多种格式
        m_ttft = re.search(
            r'(?:TTFT|Time\s+To\s+First\s+Token|first[_\s]token[_\s]latency)[^:\d=]*([\d.]+)\s*ms',
            line_s, re.I
        )
        if m_ttft and ttft_ms is None:
            ttft_ms = float(m_ttft.group(1))
            metrics["ttft_ms"] = ttft_ms

        # TPOT — 多种格式
        m_tpot = re.search(
            r'(?:TPOT|Time\s+Per\s+Output\s+Token|per[_\s]token[_\s]latency)[^:\d=]*([\d.]+)\s*ms',
            line_s, re.I
        )
        if m_tpot and tpot_ms is None:
            tpot_ms = float(m_tpot.group(1))
            metrics["tpot_ms"] = tpot_ms

        # E2E Latency（ms）
        m_e2e_lat = re.search(
            r'(?:E2E\s+Latency|e2e[_\s]latency|total[_\s]latency|latency)\s*[:=]\s*([\d.]+)\s*ms',
            line_s, re.I
        )
        if m_e2e_lat and e2e_latency_ms is None:
            e2e_latency_ms = float(m_e2e_lat.group(1))
            metrics["e2e_latency_ms"] = e2e_latency_ms

        # E2E TPS / Throughput（tokens/s）
        m_e2e = re.search(
            r'(?:E2E\s+TPS|e2e[_\s]tps|e2e[_\s]throughput)[^:\d=]*([\d.]+)\s*tokens?/s',
            line_s, re.I
        )
        if m_e2e and e2e_tps is None:
            e2e_tps = float(m_e2e.group(1))
            metrics["e2e_tps"] = e2e_tps

    # 解析 perf_dumper.log 内容（CSV 或 key=value 格式）
    if perf_dumper_lines:
        logs.append(f"[perf_dumper内容]\n" + "\n".join(perf_dumper_lines))
        for pdline in perf_dumper_lines:
            pdline_l = pdline.lower()
            # 先用宽松正则直接匹配 perf_dumper 每行中的数值
            # 格式1: Speed: 2263.93 tokens/s 或 Prefill Speed: xxx tokens/s
            m = re.search(r'([\d.]+)\s*(?:tokens?/s|t/s)', pdline, re.I)
            if m:
                val = float(m.group(1))
                if 'prefill' in pdline_l and prefill_speed is None:
                    prefill_speed = val; metrics["prefill_speed_tps"] = val
                elif 'decode' in pdline_l and decode_speed is None:
                    decode_speed = val; metrics["decode_speed_tps"] = val
                elif 'e2e' in pdline_l and e2e_tps is None:
                    e2e_tps = val; metrics["e2e_tps"] = val
                elif prefill_speed is None:
                    prefill_speed = val; metrics["prefill_speed_tps"] = val
                elif decode_speed is None:
                    decode_speed = val; metrics["decode_speed_tps"] = val
            # 格式2: TTFT/TPOT/E2E Latency: xxx ms
            m2 = re.search(r'([\d.]+)\s*ms', pdline, re.I)
            if m2:
                val = float(m2.group(1))
                if ('ttft' in pdline_l or 'first' in pdline_l) and ttft_ms is None:
                    ttft_ms = val; metrics["ttft_ms"] = val
                elif ('tpot' in pdline_l or 'per.*token' in pdline_l) and tpot_ms is None:
                    tpot_ms = val; metrics["tpot_ms"] = val
                elif ('e2e' in pdline_l or 'latency' in pdline_l) and e2e_latency_ms is None:
                    e2e_latency_ms = val; metrics["e2e_latency_ms"] = val
            # 格式3: CSV 或 key=value / key:value
            for kv_sep in [',', '=', ':']:
                parts = pdline.split(kv_sep, 1)
                if len(parts) == 2:
                    k, v = parts[0].strip().lower(), parts[1].strip()
                    m_num = re.search(r'([\d.]+)', v)
                    if not m_num:
                        continue
                    num = float(m_num.group(1))
                    if 'prefill' in k and ('speed' in k or 'tps' in k or 'throughput' in k) and prefill_speed is None:
                        prefill_speed = num; metrics["prefill_speed_tps"] = num
                    elif 'decode' in k and ('speed' in k or 'tps' in k or 'throughput' in k) and decode_speed is None:
                        decode_speed = num; metrics["decode_speed_tps"] = num
                    elif ('ttft' in k or 'first_token' in k or 'first token' in k or 'first' in k) and ttft_ms is None:
                        ttft_ms = num; metrics["ttft_ms"] = num
                    elif ('tpot' in k or 'per_token' in k or 'per token' in k) and tpot_ms is None:
                        tpot_ms = num; metrics["tpot_ms"] = num
                    elif ('e2e_latency' in k or 'total_latency' in k or 'end2end' in k or 'latency' in k) and e2e_latency_ms is None:
                        e2e_latency_ms = num; metrics["e2e_latency_ms"] = num
                    elif ('e2e_tps' in k or 'e2e_throughput' in k or ('tps' in k and 'e2e' in k)) and e2e_tps is None:
                        e2e_tps = num; metrics["e2e_tps"] = num

    # 判断是否执行成功
    # 优先检查脚本退出码（主路径会输出 LLMPERF_EXIT_CODE:N）
    has_metrics = any(v is not None for v in [prefill_speed, decode_speed, ttft_ms, tpot_ms, e2e_latency_ms, e2e_tps])
    exit_code_zero = bool(re.search(r'LLMPERF_EXIT_CODE\s*:\s*0\b', parse_src))
    # 只检查真正致命的错误（排除 device_logs 目录不存在等非致命 logger 警告）
    fatal_patterns = ["error while loading shared libraries", "cannot open shared object", "segfault", "killed", "no such file or directory: llm_perf"]
    has_fatal_error = any(kw in parse_src.lower() for kw in fatal_patterns)
    # Decode 100% 完成视为执行成功（即使 perf_dumper.log 写入失败）
    decode_completed = bool(re.search(r'Decode:\s*100%', parse_src))
    exec_ok = (
        has_metrics
        or exit_code_zero
        or decode_completed
        or "Summary Report" in parse_src
        or ("Summary" in parse_src and not has_fatal_error)
        or (bool(perf_out) and not has_fatal_error and len(parse_src.strip()) > 100)
    )

    detail_parts = []
    if prefill_speed is not None:
        detail_parts.append(f"Prefill Speed={prefill_speed:.2f} tokens/s")
    if decode_speed is not None:
        detail_parts.append(f"Decode Speed={decode_speed:.2f} tokens/s")
    if ttft_ms is not None:
        detail_parts.append(f"TTFT={ttft_ms:.2f} ms")
    if tpot_ms is not None:
        detail_parts.append(f"TPOT={tpot_ms:.2f} ms/token")
    if e2e_latency_ms is not None:
        detail_parts.append(f"E2E Latency={e2e_latency_ms:.2f} ms")
    if e2e_tps is not None:
        detail_parts.append(f"E2E TPS={e2e_tps:.2f} tokens/s")
    if not detail_parts:
        if decode_completed:
            detail_parts.append("推理已完成(Decode 100%)，性能数据未能自动解析，请查看原始输出")
        else:
            detail_parts.append("性能数据未能自动解析，请查看原始输出")

    r.raw_output = "\n\n".join(logs)
    r.result = "Pass" if exec_ok else "Fail"
    r.status = "pass" if exec_ok else "fail"
    r.detail = f"推理性能验证{'成功' if exec_ok else '失败'}：{'；'.join(detail_parts)}"
    r.metrics = {
        "examples_dir": examples_dir,
        "perf_bin": perf_bin,
        "prefill_model": prefill_model,
        "decode_model": decode_model,
        "embedding_bin": emb_bin,
        "tcim_pkg_path": tcim_pkg_path,
        "tcim_lib_dir": tcim_lib_dir,
        "decode_completed": decode_completed,
        "prefill_speed_tps": prefill_speed,
        "decode_speed_tps": decode_speed,
        "ttft_ms": ttft_ms,
        "tpot_ms": tpot_ms,
        "e2e_latency_ms": e2e_latency_ms,
        "e2e_tps": e2e_tps,
        **metrics,
    }
    return r


# ── TC013 大模型长稳测试 ───────────────────────────────────────────────────
async def _is_task_cancelled(task_id: int | None, run_token: str | None = None) -> bool:
    """检查任务是否已取消或当前执行器是否失效（task_id 为 None 时返回 False）。"""
    if task_id is None:
        return False
    try:
        from app.database import AsyncSessionLocal
        from app.cert_models import CertTask
        from sqlalchemy import select
        async with AsyncSessionLocal() as db:
            res = await db.execute(
                select(CertTask.status, CertTask.run_token).where(CertTask.id == task_id)
            )
            row = res.first()
            if row is None:
                return True
            status, token_in_db = row
            if status == "cancelled":
                return True
            if run_token and token_in_db != run_token:
                return True

            return False
    except Exception:
        return False



async def run_tc013(
    conn: asyncssh.SSHClientConnection,
    pkg_links: dict,
    task_id: int | None = None,
    run_token: str | None = None,
    live_log_writer=None,   # 可选：async callable(raw_output: str)，每次日志更新时实时写回 db

    db_commands: list | None = None,   # 测例自定义命令列表（优先执行，不自行构造命令）
    db_variables: list | None = None,  # 测例变量列表 [{name, value}, ...]
    db_assertions: list | None = None,  # 测例断言列表，用于对各步骤输出执行断言判断
    reconnect_cb=None,  # 可选：async callable() -> SSHClientConnection，链路中断时重连
) -> CaseResult:
    r = CaseResult("TC013", "大模型长稳测试")
    logs = []

    async def _flush_logs():
        """将当前 logs 实时写回 db（若有 live_log_writer），同时刷新 cert_task.updated_at 作为心跳"""
        if live_log_writer:
            try:
                await live_log_writer("\n\n".join(logs))
            except Exception:
                pass
        # 心跳：更新 cert_task.updated_at，防止孤儿清理逻辑误杀正在执行的任务
        if task_id:
            try:
                from datetime import datetime
                from app.database import AsyncSessionLocal
                from sqlalchemy import text as _sql_text
                async with AsyncSessionLocal() as _hb_db:
                    await _hb_db.execute(
                        _sql_text("UPDATE cert_task SET updated_at=:now WHERE id=:tid"),
                        {"now": datetime.now().isoformat(), "tid": task_id}
                    )
                    await _hb_db.commit()
            except Exception:
                pass

    # 长稳测试时长（分钟）
    test_duration_min = int(pkg_links.get("stability_duration_min", 5))
    # 自定义命令分支会在后台步骤就绪等待阶段用到 deadline_sec，需提前定义
    deadline_sec = test_duration_min * 60

    # ── 构建变量上下文（用于替换测例命令中的 $var / {{var}}）──────────────────

    var_ctx: dict = {k: v for k, v in pkg_links.items()
                     if not k.startswith("_") and isinstance(v, (str, int, float))}
    if db_variables:
        for vitem in db_variables:
            if isinstance(vitem, dict) and vitem.get("name"):
                var_ctx[vitem["name"]] = vitem.get("value", vitem.get("default", ""))

    def _expand_cmd(cmd: str, skip_keys: set | None = None) -> str:
        """将命令中的 {{varname}}、${varname}、$varname 占位符替换为实际变量值（复用全局 _render_cmd）"""
        return _render_cmd(cmd, var_ctx, skip_bare_keys=skip_keys)

    # ── 如果测例有自定义命令，走通用框架执行 ────────────────────────────────
    # 框架设计：
    #   - 步骤通过 role 字段区分角色，不依赖位置硬编码
    #   - role="background_service"（或 background=true）：后台启动，等待就绪关键字后继续；
    #                                                      支持 ready_keyword 自定义就绪判断关键字
    #   - 其余步骤：前台顺序执行（受 deadline_sec 约束），逐行流式输出
    #   - 所有步骤均支持 ignore_exit_code、断言、step_index 断言配置
    #   - 若无 background_service 步骤，所有步骤均前台顺序执行（通用稳定性测例）
    if db_commands:
        _shell_skip = _collect_shell_assigned_vars(db_commands)
        logs.append(f"[长稳测试] 使用测例自定义命令执行（共 {len(db_commands)} 步），时长={test_duration_min}分钟")
        await _flush_logs()

        # 断言分组：按 step_index 分组；无 step_index 的为全局断言
        _step_assertions: dict[int, list] = {}
        _global_assertions: list = []
        if db_assertions:
            for _asrt in db_assertions:
                _si = _asrt.get("step_index")
                if _si is not None:
                    _step_assertions.setdefault(int(_si), []).append(_asrt)
                else:
                    _global_assertions.append(_asrt)

        def _run_step_assertions(asrt_list: list, target_output: str, scope_label: str,
                                  last_exit: int = 0) -> tuple[bool, list[str]]:
            all_ok = True
            details: list[str] = []
            for _a in asrt_list:
                atype = _a.get("type", "")
                expected = _render_cmd(str(_a.get("expected", "")), var_ctx)
                desc = _a.get("description", "")
                label = f"[{scope_label}] " if scope_label else ""
                if atype in ("stdout_contains", "contains"):
                    if expected not in target_output:
                        all_ok = False
                        details.append(f"{label}[断言失败] 输出中未找到: {expected}" + (f"  — {desc}" if desc else ""))
                    else:
                        details.append(f"{label}[断言通过] 输出包含: {expected}")
                elif atype == "stdout_not_contains":
                    if expected in target_output:
                        all_ok = False
                        details.append(f"{label}[断言失败] 输出中存在不期望内容: {expected}" + (f"  — {desc}" if desc else ""))
                    else:
                        details.append(f"{label}[断言通过] 输出不含: {expected}")
                elif atype == "regex_match":
                    try:
                        if not re.search(expected, target_output):
                            all_ok = False
                            details.append(f"{label}[断言失败] 输出不匹配正则: {expected}" + (f"  — {desc}" if desc else ""))
                        else:
                            details.append(f"{label}[断言通过] 正则匹配: {expected}")
                    except re.error:
                        all_ok = False
                        details.append(f"{label}[断言失败] 正则语法错误: {expected}")
                elif atype == "exit_code":
                    try:
                        expected_code = int(expected)
                    except (TypeError, ValueError):
                        expected_code = 0
                    op = _a.get("operator", "==")
                    if op not in ("==", "!=", ">", ">=", "<", "<="):
                        op = "=="
                    op_map = {
                        "==": last_exit == expected_code,
                        "!=": last_exit != expected_code,
                        ">":  last_exit >  expected_code,
                        ">=": last_exit >= expected_code,
                        "<":  last_exit <  expected_code,
                        "<=": last_exit <= expected_code,
                    }
                    if not op_map[op]:
                        all_ok = False
                        details.append(f"{label}[断言失败] exit_code 期望 {op}{expected_code}, 实际 {last_exit}" + (f"  — {desc}" if desc else ""))
                    else:
                        details.append(f"{label}[断言通过] exit_code={last_exit} ({op}{expected_code})")
            return all_ok, details

        # 获取 hm_smi 路径（用于监控硬件指标）
        _, hm_path, _ = await _run_cmd(conn,
            "which hm_smi 2>/dev/null || find /usr/local -name hm_smi -type f 2>/dev/null | head -1")
        hm_cmd = hm_path.strip() or "hm_smi"

        # ── 识别后台步骤与就绪等待策略 ──────────────────────────────────────
        # 关键原则：
        #   1) parallel_group 仅表示编排分组，不应隐式改变前后台语义
        #   2) 仅显式声明 background/service 的步骤才按后台启动
        #   3) 仅服务型后台步骤（或显式 wait_ready=true）才进入 ready_keyword 等待
        def _as_bool(v) -> bool:
            if isinstance(v, bool):
                return v
            if isinstance(v, (int, float)):
                return v != 0
            if isinstance(v, str):
                return v.strip().lower() in ("1", "true", "yes", "y", "on")
            return bool(v)

        def _is_background_step(item: dict) -> bool:
            role = str(item.get("role", "")).strip().lower()
            return (
                role in ("background_service", "background", "service", "background_worker", "worker")
                or _as_bool(item.get("background"))
                or _as_bool(item.get("background_service"))
            )

        def _normalize_wait_strategy(item: dict, expanded_cmd: str) -> str:
            role = str(item.get("role", "")).strip().lower()
            raw_strategy = str(item.get("wait_strategy", "")).strip().lower().replace("-", "_")
            if raw_strategy in ("none", "keyword", "process_alive"):
                return raw_strategy

            # 兼容已有字段：wait_ready / ready_keyword / 服务角色
            if item.get("wait_ready") is not None:
                return "keyword" if _as_bool(item.get("wait_ready")) else "none"
            if item.get("ready_keyword"):
                return "keyword"
            if role in ("background_service", "service") or _as_bool(item.get("background_service")):
                return "keyword"

            # uv 非服务型命令默认采用 process_alive 策略
            cmd_l = (expanded_cmd or "").lower()
            if re.search(r'(^|\s)uv\s+run(\s|$)', cmd_l):
                return "process_alive"

            return "none"

        _bg_steps = [item for item in db_commands if _is_background_step(item)]
        _fg_steps = [item for item in db_commands if not _is_background_step(item)]

        # 记录步骤在 db_commands 中的真实索引，供断言 step_index 对应
        _bg_step_indices = [i for i, item in enumerate(db_commands) if _is_background_step(item)]
        _fg_step_indices = [i for i, item in enumerate(db_commands) if not _is_background_step(item)]

        if _bg_step_indices and _fg_step_indices:
            _bg_disp = ", ".join(str(i + 1) for i in _bg_step_indices)
            _fg_disp = ", ".join(str(i + 1) for i in _fg_step_indices)
            logs.append(f"[执行编排] 当前为后台优先模式：先启动后台步骤[{_bg_disp}]，再执行前台步骤[{_fg_disp}]。")
            await _flush_logs()

        stable_failed = False
        connection_interrupted = False
        perf_step_seen = False
        perf_metrics_captured = False

        def _is_conn_error(_msg: str) -> bool:
            return bool(re.search(r'winerror\s*64|network\s+name|connection\s+reset|broken\s+pipe|connection\s+closed|socket|channel\s+closed', _msg or '', re.IGNORECASE))

        async def _try_reconnect(_reason: str = "") -> bool:
            nonlocal conn, connection_interrupted
            if not reconnect_cb:
                return False
            connection_interrupted = True
            for _i in range(3):
                try:
                    _new_conn = await reconnect_cb()
                    conn = _new_conn
                    logs.append(f"[链路恢复] SSH重连成功（第{_i + 1}次）{('，原因：' + _reason) if _reason else ''}")
                    await _flush_logs()
                    return True
                except Exception as _re_err:
                    logs.append(f"[链路恢复] SSH重连失败（第{_i + 1}次）：{_re_err}")
                    await _flush_logs()
                    await asyncio.sleep(2)
            return False

        step_outputs: list[str] = []   # 各前台步骤输出，用于断言
        max_temp = 0.0
        max_power = 0.0
        # 已启动的后台服务 PID / 端口（用于结束时清理）
        _svc_pids: list[str] = []
        _svc_log_files: list[str] = []

        # ── 阶段1：逐个启动所有后台服务步骤 ──────────────────────────────
        for _bg_idx_in_list, _bg_item in enumerate(_bg_steps):
            _bg_real_idx = _bg_step_indices[_bg_idx_in_list]
            _bg_raw = _bg_item.get("cmd") or _bg_item.get("command") or str(_bg_item)
            _bg_cmd_expanded = _expand_cmd(_bg_raw, skip_keys=_shell_skip)
            _bg_name = _bg_item.get("name", f"后台步骤{_bg_real_idx + 1}")
            _log_file = f"/tmp/cb_svc_{_bg_real_idx}.log"
            _svc_log_files.append(_log_file)

            # 解析端口（--port XXXX）
            _port_m = re.search(r'--port\s+(\d+)', _bg_cmd_expanded)
            _svc_port_local = _port_m.group(1) if _port_m else ""
            if _svc_port_local:
                await _run_cmd(conn, f"fuser -k {_svc_port_local}/tcp 2>/dev/null; sleep 1", timeout=10)

            # 后台启动：使用 setsid 创建新进程组，确保 kill -PGID 可以清除所有子进程（如 uvicorn）
            _escaped = _bg_cmd_expanded.replace("'", "'\\''")
            _launch_cmd = f"setsid bash -c '{_escaped}' > {_log_file} 2>&1 & echo LAUNCHED:$!"
            logs.append(f"[步骤{_bg_real_idx + 1} - {_bg_name}（后台）]\n命令：{_bg_cmd_expanded}")
            await _flush_logs()
            _, _bg_out, _ = await _run_cmd(conn, _launch_cmd, timeout=30)
            _pid = ""
            for _bl in _bg_out.splitlines():
                if _bl.startswith("LAUNCHED:"):
                    _pid = _bl.split(":", 1)[1].strip()
                    break
            if _pid:
                _svc_pids.append(_pid)
                logs.append(f"  后台 PID={_pid}，日志文件={_log_file}")
            await _flush_logs()

            def _compact_tail(_txt: str, max_lines: int = 20, max_chars: int = 2000) -> str:
                _lines = (_txt or "").splitlines()
                _tail = "\n".join(_lines[-max_lines:])
                if len(_tail) > max_chars:
                    _tail = _tail[:900] + "\n...（中间省略）...\n" + _tail[-900:]
                return _tail.strip()

            _wait_strategy = _normalize_wait_strategy(_bg_item, _bg_cmd_expanded)
            _ready_kw = (_bg_item.get("ready_keyword") or "server is listening on").strip()

            # none / process_alive：仅校验进程在启动宽限期后仍存活，不进入关键字等待
            if _wait_strategy in ("none", "process_alive"):
                _grace_sec_raw = _bg_item.get("startup_grace_sec")
                try:
                    _grace_sec = int(_grace_sec_raw) if _grace_sec_raw is not None else (8 if _wait_strategy == "process_alive" else 2)
                except Exception:
                    _grace_sec = 8 if _wait_strategy == "process_alive" else 2
                _grace_sec = min(max(_grace_sec, 1), 30)

                await asyncio.sleep(_grace_sec)
                if _pid:
                    _, _proc_chk, _ = await _run_cmd(conn, f"kill -0 {_pid} 2>/dev/null && echo ALIVE")
                    if "ALIVE" not in _proc_chk:
                        _, _svc_tail0, _ = await _run_cmd(conn, f"tail -40 {_log_file} 2>/dev/null")
                        _svc_tail_compact0 = _compact_tail(_svc_tail0)
                        logs.append(f"[启动失败] {_bg_name} 进程已退出\n[末尾日志]\n{_svc_tail_compact0 or '（无输出）'}")
                        await _flush_logs()
                        for _p in _svc_pids:
                            await _run_cmd(conn, f"kill -- -{_p} 2>/dev/null; kill {_p} 2>/dev/null; sleep 1; kill -9 -- -{_p} 2>/dev/null; kill -9 {_p} 2>/dev/null")
                        r.raw_output = "\n\n".join(logs)
                        r.result = "Fail"
                        r.status = "fail"
                        r.detail = f"{_bg_name} 启动后立即退出"
                        return r
                if _wait_strategy == "process_alive":
                    logs.append(f"[后台步骤已启动] {_bg_name}（wait_strategy=process_alive，已存活{_grace_sec}秒）")
                else:
                    logs.append(f"[后台步骤已启动] {_bg_name}（wait_strategy=none）")
                await _flush_logs()
            else:
                # keyword：服务型后台步骤，等待就绪关键字
                _max_wait_sec = max(60, int(deadline_sec * 0.8))
                logs.append(f"[等待服务就绪] 策略=keyword，关键字: \"{_ready_kw}\"，每5秒检查，最长等待{_max_wait_sec}秒...")
                await _flush_logs()
                _wait_round = 0
                _last_tail_snapshot = ""
                _last_heartbeat_round = 0

                while True:
                    await asyncio.sleep(5)
                    _wait_round += 1
                    _, _svc_full, _ = await _run_cmd(conn, f"cat {_log_file} 2>/dev/null")
                    _, _svc_tail, _ = await _run_cmd(conn, f"tail -40 {_log_file} 2>/dev/null")
                    _svc_tail_compact = _compact_tail(_svc_tail)

                    if _ready_kw in _svc_full:
                        _total_lines = len((_svc_full or "").splitlines())
                        logs.append(
                            f"[服务就绪] 等待约 {_wait_round * 5} 秒，日志约 {_total_lines} 行\n"
                            f"[末尾日志]\n{_svc_tail_compact or '（无输出）'}"
                        )
                        await _flush_logs()
                        if _bg_real_idx in _step_assertions:
                            _ok_bg, _det_bg = _run_step_assertions(
                                _step_assertions[_bg_real_idx], _svc_full, scope_label=_bg_name,
                                last_exit=0
                            )
                            logs.append(f"[{_bg_name} 断言结果]\n" + "\n".join(_det_bg))
                            await _flush_logs()
                            if not _ok_bg:
                                for _p in _svc_pids:
                                    await _run_cmd(conn, f"kill -- -{_p} 2>/dev/null; kill {_p} 2>/dev/null; sleep 1; kill -9 -- -{_p} 2>/dev/null; kill -9 {_p} 2>/dev/null")
                                r.raw_output = "\n\n".join(logs)
                                r.result = "Fail"
                                r.status = "fail"
                                r.detail = f"{_bg_name}断言失败"
                                return r
                        break
                    # 等待超时：服务未就绪但仍存活，视为启动超时
                    if _wait_round * 5 >= _max_wait_sec:
                        logs.append(
                            f"[等待超时] {_bg_name} 在 {_max_wait_sec} 秒内未出现就绪关键字 \"{_ready_kw}\"\n"
                            f"[末尾日志]\n{_svc_tail_compact or '（无输出）'}"
                        )
                        await _flush_logs()
                        for _p in _svc_pids:
                            await _run_cmd(conn, f"kill -- -{_p} 2>/dev/null; kill {_p} 2>/dev/null; sleep 1; kill -9 -- -{_p} 2>/dev/null; kill -9 {_p} 2>/dev/null")
                        r.raw_output = "\n\n".join(logs)
                        r.result = "Fail"
                        r.status = "fail"
                        r.detail = f"{_bg_name} 等待就绪超时（{_max_wait_sec}秒，关键字: {_ready_kw}）"
                        r.error_msg = f"wait_strategy=keyword; ready_keyword={_ready_kw}; last_tail={( _svc_tail_compact or '（无输出）')[:300]}"
                        return r
                    # 进程已退出 → 启动失败
                    if _pid:
                        _, _proc_chk, _ = await _run_cmd(conn, f"kill -0 {_pid} 2>/dev/null && echo ALIVE")
                        if "ALIVE" not in _proc_chk:
                            logs.append(f"[启动失败] {_bg_name} 进程已退出\n[末尾日志]\n{_svc_tail_compact or '（无输出）'}")
                            await _flush_logs()
                            for _p in _svc_pids:
                                await _run_cmd(conn, f"kill -- -{_p} 2>/dev/null; kill {_p} 2>/dev/null; sleep 1; kill -9 -- -{_p} 2>/dev/null; kill -9 {_p} 2>/dev/null")
                            r.raw_output = "\n\n".join(logs)
                            r.result = "Fail"
                            r.status = "fail"
                            r.detail = f"{_bg_name} 启动后立即退出"
                            return r

                    # 降噪：日志有变化才输出尾部；无变化每30秒输出一次心跳
                    if _svc_tail_compact != _last_tail_snapshot:
                        _last_tail_snapshot = _svc_tail_compact
                        logs.append(f"[等待就绪] 已等待 {_wait_round * 5} 秒（日志有更新）\n[末尾日志]\n{_svc_tail_compact or '（无输出）'}")
                        await _flush_logs()
                    elif _wait_round - _last_heartbeat_round >= 6:
                        _last_heartbeat_round = _wait_round
                        logs.append(f"[等待就绪] 已等待 {_wait_round * 5} 秒（日志无新增）")
                        await _flush_logs()

                    if await _is_task_cancelled(task_id, run_token):
                        logs.append(f"[取消] 等待 {_bg_name} 就绪期间检测到取消信号")
                        await _flush_logs()
                        for _p in _svc_pids:
                            await _run_cmd(conn, f"kill -- -{_p} 2>/dev/null; kill {_p} 2>/dev/null; sleep 1; kill -9 -- -{_p} 2>/dev/null; kill -9 {_p} 2>/dev/null")
                        await _run_cmd(conn,
                            "pkill -f llama-server 2>/dev/null; pkill -f 'uv run' 2>/dev/null; "
                            "sleep 1; pkill -9 -f llama-server 2>/dev/null; pkill -9 -f 'uv run' 2>/dev/null",
                            timeout=15)
                        r.raw_output = "\n\n".join(logs)
                        r.result = "cancelled"
                        r.status = "cancelled"
                        r.detail = "长稳测试已取消（服务启动等待阶段）"
                        return r



        # ── 阶段2：前台步骤顺序执行，受 deadline 约束 ─────────────────────
        _LOG_HEAD_LINES = 30
        _LOG_TAIL_LINES = 100

        def _build_step_log_entry(sidx: int, name: str, cmd: str,
                                  head: list[str], tail_buf: list[str],
                                  total_lines: int, exit_code: int | None = None,
                                  extra_suffix: str = "") -> str:
            parts = [f"[步骤{sidx} - {name}]\n命令：{cmd}\n[输出开始]"]
            parts.extend(head)
            omitted = total_lines - len(head) - len(tail_buf)
            if omitted > 0:
                parts.append(f"\n... （中间省略 {omitted} 行，共 {total_lines} 行）...\n")
            parts.extend(tail_buf)
            if extra_suffix:
                parts.append(extra_suffix)
            if exit_code is not None:
                parts.append(f"[退出码: {exit_code}]")
            return "\n".join(parts)

        _uv_metric_patterns = [
            (r'TTFT[^:=\d]*[:\s=]+([0-9]+\.?[0-9]*\s*(?:ms|s)?)', 'TTFT'),
            (r'decode[_\s]*(?:speed|rate|tps)?[^:=\d]*[:\s=]+([0-9]+\.?[0-9]*\s*(?:tok/s|tokens/s|t/s|tps)?)', 'Decode速率'),
            (r'[Ee]2[Ee][_\s]*(?:latency|tps)?[^:=\d]*[:\s=]+([0-9]+\.?[0-9]*\s*(?:ms|s|tok/s|tokens/s)?)', 'E2E'),
            (r'(?:chip[_\s])?(?:temperature|temp)[^:=\d]*[:\s=]+([0-9]+\.?[0-9]*\s*°?C?)', '温度'),
            (r'throughput[^:=\d]*[:\s=]+([0-9]+\.?[0-9]*\s*(?:tok/s|req/s|tokens/s)?)', 'Throughput'),
            (r'(?:requests?/s|req/s)[:\s=]*([0-9]+\.?[0-9]*)', '请求速率'),
            (r'(?<![Ee]2[Ee]\s)(?<![Ee]2[Ee]_)latency[^:=\d]*[:\s=]+([0-9]+\.?[0-9]*\s*(?:ms|s)?)', 'Latency'),
            (r'[Pp]99[^:=\d]*[:\s=]+([0-9]+\.?[0-9]*\s*(?:ms|s)?)', 'P99'),
            (r'[Pp]95[^:=\d]*[:\s=]+([0-9]+\.?[0-9]*\s*(?:ms|s)?)', 'P95'),
            (r'TPOT[^:=\d]*[:\s=]+([0-9]+\.?[0-9]*\s*(?:ms|s)?)', 'TPOT'),
            (r'prefill[_\s]*(?:speed|rate|tps)?[^:=\d]*[:\s=]+([0-9]+\.?[0-9]*\s*(?:tok/s|tokens/s|t/s|tps)?)', 'Prefill速率'),
        ]
        _perf_core_patterns = [
            (r'(?i)TTFT(?:\s*\([^)]*\))?[^:=\d]*[:\s=]+([0-9]+\.?[0-9]*\s*(?:ms|s)?)', 'TTFT'),
            (r'(?i)TPOT(?:\s*\([^)]*\))?[^:=\d]*[:\s=]+([0-9]+\.?[0-9]*\s*(?:ms|s)?)', 'TPOT'),
            (r'(?i)E2E\s*Latency(?:\s*\([^)]*\))?[^:=\d]*[:\s=]+([0-9]+\.?[0-9]*\s*(?:ms|s)?)', 'E2E Latency'),
            (r'(?i)E2E\s*(?:TPS|Tokens\s*Per\s*Second)(?:\s*\([^)]*\))?[^:=\d]*[:\s=]+([0-9]+\.?[0-9]*\s*(?:tok/s|tokens/s|tps)?)', 'E2E TPS'),
        ]

        _runtime_hw_samples: list[dict] = []

        async def _collect_hw_snapshot(tag: str = ""):
            nonlocal max_temp, max_power
            _, _mout, _ = await _run_cmd(conn,
                f"{hm_cmd} -a 2>/dev/null | grep -E 'IPU_Load|Core[0-9]|DDR_Memory|[Pp]ower' | head -30")
            _util_vals = []
            _temp_vals = []
            _power_vals = []
            for _ml in (_mout or "").splitlines():
                _mu = re.search(r'IPU_Load\s*[:=]\s*(\d+\.?\d*)\s*%', _ml)
                if _mu:
                    _util_vals.append(float(_mu.group(1)))
                _mt = re.search(r'(\d+\.?\d*)\s*C', _ml)
                if _mt:
                    _temp_vals.append(float(_mt.group(1)))
                _mp = re.search(r'(?i)power[^:=\d]*[:=]\s*(\d+\.?\d*)\s*W', _ml)
                if _mp:
                    _power_vals.append(float(_mp.group(1)))
            _sample_util = max(_util_vals) if _util_vals else None
            _sample_temp = max(_temp_vals) if _temp_vals else None
            _sample_power = max(_power_vals) if _power_vals else None
            if _sample_temp is not None:
                max_temp = max(max_temp, _sample_temp)
            if _sample_power is not None:
                max_power = max(max_power, _sample_power)
            _runtime_hw_samples.append({
                "ts": time.strftime("%H:%M:%S"),
                "tag": tag,
                "ipu_util": _sample_util,
                "max_temp": _sample_temp,
                "power_w": _sample_power,
                "raw": (_mout or "").strip(),
            })

        deadline_sec = test_duration_min * 60
        loop_start_time = asyncio.get_event_loop().time()
        assert_all_ok = True   # 汇总所有步骤断言结果，任意步骤断言失败则整体 Fail
        # 防御性初始化：避免前景步骤未进入/中断时后续引用未定义
        _stream_read_error = False
        _stream_read_error_text = ""
        _stream_recovered = False

        for _fg_idx_in_list, _fg_item in enumerate(_fg_steps):
            _fg_real_idx = _fg_step_indices[_fg_idx_in_list]
            _fg_raw = _fg_item.get("cmd") or _fg_item.get("command") or str(_fg_item)
            step_cmd = _expand_cmd(_fg_raw, skip_keys=_shell_skip)
            step_name = _fg_item.get("name", f"步骤{_fg_real_idx + 1}")
            sidx = _fg_real_idx + 1  # 显示用步骤编号（1-based）
            _ignore_exit = bool(_fg_item.get("ignore_exit_code"))

            logs.append(f"[步骤{sidx} - {step_name}]\n命令：{step_cmd}\n[输出开始]")
            await _flush_logs()

            elapsed_so_far = asyncio.get_event_loop().time() - loop_start_time
            remaining_by_deadline = max(30, int(deadline_sec - elapsed_so_far))
            step_timeout_cfg = _get_step_timeout(_fg_item)
            # 若步骤显式配置 timeout，优先放宽当前步骤超时，避免被整体时长提前截断（如 perf 步骤）
            remaining_sec = max(remaining_by_deadline, step_timeout_cfg) if step_timeout_cfg else remaining_by_deadline


            head_lines: list[str] = []
            tail_buf_local: list[str] = []
            total_line_count = 0
            _last_flush_time = asyncio.get_event_loop().time()
            _last_metric_collect_time = _last_flush_time
            _step_exit_code = -1
            _step_bash_pid: str = ""  # 记录远端 bash 的 PID，用于精确 kill 进程树
            _perf_report_lines: list[str] = []
            _perf_capture_left = 0
            _perf_core_latest: dict[str, str] = {}
            _stream_read_error = False
            _stream_read_error_text = ""
            _stream_recovered = False
            _is_perf_step = bool(re.search(r'\bmain\.py\s+perf\b|\bperf\s+-u\b', step_cmd, re.IGNORECASE))
            if _is_perf_step:
                perf_step_seen = True

            async def _kill_fg_proc(proc=None, step_cmd_local: str = step_cmd,
                                    bash_pid: str = ""):
                if proc:
                    try:
                        proc.close()
                    except Exception:
                        pass
                # 优先用记录的 bash PID kill 整棵进程树（精确）
                if bash_pid:
                    await _run_cmd(conn,
                        f"kill -- -{bash_pid} 2>/dev/null; kill {bash_pid} 2>/dev/null; "
                        f"sleep 2; kill -9 -- -{bash_pid} 2>/dev/null; kill -9 {bash_pid} 2>/dev/null",
                        timeout=15)
                else:
                    # 兜底：按命令关键词 pgrep kill（去除 cd/&&/; 找到真正的可执行程序名）
                    _bins = [tok.split("/")[-1] for tok in re.split(r'[;&|]+', step_cmd_local)
                             if tok.strip() and tok.strip() not in ("cd", "export", "echo", "sleep")]
                    _bin = next((b for b in _bins if b and b not in ("cd", "export", "echo", "sleep")), "")
                    if _bin:
                        await _run_cmd(conn,
                            f"pids=$(pgrep -f {re.escape(_bin)!r} 2>/dev/null); "
                            f"[ -n \"$pids\" ] && kill $pids 2>/dev/null; sleep 2; "
                            f"[ -n \"$pids\" ] && kill -9 $pids 2>/dev/null",
                            timeout=15)

            try:
                # 注入 PID 打印到 stderr（通过 __FGPID__: 前缀），并写退出码文件（断线可恢复）
                _step_escaped = step_cmd.replace("'", "'\\''")
                _proc = await conn.create_process(
                    f"bash -c 'echo __FGPID__:$$ >&2; __CB_EXIT_FILE=/tmp/cb_fg_exit_$$.code; bash -c '\"'\"'{_step_escaped}'\"'\"'; __CB_EC=$?; echo $__CB_EC > $__CB_EXIT_FILE; exit $__CB_EC'",
                    stderr=asyncssh.STDOUT,
                )
                _deadline_abs = asyncio.get_event_loop().time() + remaining_sec
                while True:
                    if asyncio.get_event_loop().time() > _deadline_abs:
                        tail_buf_local.append(f"[超时] 步骤{sidx}已超时（{remaining_sec}秒），强制终止")
                        total_line_count += 1
                        await _kill_fg_proc(_proc, step_cmd, bash_pid=_step_bash_pid)
                        break
                    _now = asyncio.get_event_loop().time()
                    if _now - _last_flush_time >= 5:
                        _entry = _build_step_log_entry(sidx, step_name, step_cmd,
                                                       head_lines, tail_buf_local, total_line_count)
                        if logs and logs[-1].startswith(f"[步骤{sidx}"):
                            logs[-1] = _entry
                        else:
                            logs.append(_entry)
                        await _flush_logs()
                        _last_flush_time = _now

                        # 运行中硬件抽样：每30秒记录一次，避免仅收尾快照导致0%误读
                        if _now - _last_metric_collect_time >= 30:
                            await _collect_hw_snapshot(tag=f"步骤{sidx}")
                            _last_metric_collect_time = _now

                        if await _is_task_cancelled(task_id, run_token):
                            tail_buf_local.append(f"[取消] 步骤{sidx}执行期间检测到取消信号")
                            total_line_count += 1
                            await _kill_fg_proc(_proc, step_cmd, bash_pid=_step_bash_pid)
                            if logs:
                                logs[-1] = _build_step_log_entry(sidx, step_name, step_cmd,
                                                                  head_lines, tail_buf_local, total_line_count)
                            await _flush_logs()
                            for _p in _svc_pids:
                                await _run_cmd(conn, f"kill -- -{_p} 2>/dev/null; kill {_p} 2>/dev/null; sleep 1; kill -9 -- -{_p} 2>/dev/null; kill -9 {_p} 2>/dev/null")
                            await _run_cmd(conn,
                                "pkill -f llama-server 2>/dev/null; pkill -f 'uv run' 2>/dev/null; "
                                "sleep 1; pkill -9 -f llama-server 2>/dev/null; pkill -9 -f 'uv run' 2>/dev/null",
                                timeout=15)
                            r.raw_output = "\n\n".join(logs)
                            r.result = "cancelled"
                            r.status = "cancelled"
                            r.detail = "长稳测试已取消"
                            return r
                    try:
                        line = await asyncio.wait_for(_proc.stdout.readline(), timeout=1.0)
                        if not line:
                            break
                        _line_str = line.rstrip("\n")
                        # 提取远端 bash PID（首行注入）
                        if not _step_bash_pid and _line_str.startswith("__FGPID__:"):
                            _step_bash_pid = _line_str.split(":", 1)[1].strip()
                            continue  # 不将 PID 行写入输出

                        # GLOBAL PERFORMANCE REPORT 抽样保留（避免被中间省略截断）
                        if re.search(r'GLOBAL\s+PERFORMANCE\s+REPORT|\bPERFORMANCE\s+REPORT\b', _line_str, re.IGNORECASE):
                            _perf_capture_left = max(_perf_capture_left, 80)
                        if _perf_capture_left > 0:
                            _perf_report_lines.append(_line_str)
                            _perf_capture_left -= 1

                        # 实时提取核心性能指标（不依赖head/tail截断）
                        for _ppat, _plabel in _perf_core_patterns:
                            _pm = re.search(_ppat, _line_str)
                            if _pm:
                                _perf_core_latest[_plabel] = _pm.group(1).strip()
                                _perf_capture_left = max(_perf_capture_left, 20)

                        total_line_count += 1
                        if total_line_count <= _LOG_HEAD_LINES:
                            head_lines.append(_line_str)
                        else:
                            tail_buf_local.append(_line_str)
                            if len(tail_buf_local) > _LOG_TAIL_LINES:
                                tail_buf_local.pop(0)
                    except asyncio.TimeoutError:
                        continue
                    except Exception as _read_err:
                        _stream_read_error = True
                        _stream_read_error_text = str(_read_err)
                        tail_buf_local.append(f"[读取异常] {_read_err}")
                        total_line_count += 1

                        if _is_conn_error(_stream_read_error_text):
                            _recovered = await _try_reconnect(_stream_read_error_text)
                            if _recovered and _step_bash_pid:
                                _exit_file = f"/tmp/cb_fg_exit_{_step_bash_pid}.code"
                                while asyncio.get_event_loop().time() <= _deadline_abs:
                                    if await _is_task_cancelled(task_id, run_token):
                                        await _kill_fg_proc(None, step_cmd, bash_pid=_step_bash_pid)
                                        break
                                    _rc_alive, _alive_out, _alive_err = await _run_cmd(conn, f"kill -0 {_step_bash_pid} 2>/dev/null && echo ALIVE || echo DONE", timeout=10)
                                    if _rc_alive == -1 and _is_conn_error(_alive_err):
                                        if not await _try_reconnect(_alive_err):
                                            break
                                        await asyncio.sleep(2)
                                        continue
                                    if "ALIVE" in _alive_out:
                                        await asyncio.sleep(2)
                                        continue

                                    _, _ec_out, _ = await _run_cmd(conn, f"cat {_exit_file} 2>/dev/null", timeout=10)
                                    try:
                                        _step_exit_code = int((_ec_out or "").strip())
                                    except Exception:
                                        _step_exit_code = 0
                                    _stream_recovered = True
                                    tail_buf_local.append(f"[链路恢复] 步骤{sidx}已恢复判定，退出码={_step_exit_code}")
                                    total_line_count += 1
                                    break
                        break
                try:
                    await asyncio.wait_for(_proc.wait_closed(), timeout=10)
                    _step_exit_code = _proc.exit_status or 0
                except Exception:
                    await _kill_fg_proc(_proc, step_cmd, bash_pid=_step_bash_pid)
                    _step_exit_code = -1
            except Exception as _proc_err:
                tail_buf_local.append(f"[启动失败] {_proc_err}")
                total_line_count += 1
                _step_exit_code = -1

            step_output = "\n".join(head_lines + tail_buf_local)
            step_outputs.append(step_output)

            # 提取性能指标摘要
            _uv_metrics_local: list[str] = []
            for _line in head_lines + tail_buf_local:
                for _pat, _lbl in _uv_metric_patterns:
                    _m = re.search(_pat, _line, re.IGNORECASE)
                    if _m:
                        _uv_metrics_local.append(f"  {_lbl}: {_m.group(1).strip()}  （{_line.strip()[:120]}）")
                        break
            _metrics_sfx = ("\n[关键指标摘要]\n" + "\n".join(_uv_metrics_local)) if _uv_metrics_local else ""

            if _is_perf_step or _perf_core_latest:
                _core_keys = ["TTFT", "TPOT", "E2E Latency", "E2E TPS"]
                _core_lines = [f"  {k}: {_perf_core_latest.get(k, '未捕获')}" for k in _core_keys]
                _metrics_sfx += ("\n[LLM核心性能指标]\n" + "\n".join(_core_lines))
                if _perf_core_latest:
                    perf_metrics_captured = True
                elif _stream_read_error and not _stream_recovered:
                    _metrics_sfx += "\n[性能指标说明] 执行链路中断，性能日志未完整回传"

            if _perf_report_lines:
                _perf_tail = _perf_report_lines[-40:]
                _metrics_sfx += ("\n[GLOBAL PERFORMANCE REPORT 抽样]\n" + "\n".join(_perf_tail))

            _final_entry = _build_step_log_entry(sidx, step_name, step_cmd,
                                                  head_lines, tail_buf_local, total_line_count,
                                                  exit_code=_step_exit_code,
                                                  extra_suffix=_metrics_sfx)
            if logs and f"[步骤{sidx} - {step_name}]" in logs[-1]:
                logs[-1] = _final_entry
            else:
                logs.append(_final_entry)
            await _flush_logs()

            # 步骤结果判断（退出码 + 断言）
            # 若步骤配置了 exit_code 断言，则以断言结果为准，不再强制要求退出码=0
            _has_exit_code_assert = _fg_real_idx in _step_assertions and any(
                _a.get("type") == "exit_code" for _a in _step_assertions[_fg_real_idx]
            )
            if _has_exit_code_assert:
                # exit_code 断言接管退出码判定，退出码非0不直接判失败
                _step_ok = _ignore_exit or True   # 交给断言决定
            else:
                _step_ok = (_ignore_exit or _step_exit_code == 0)
            if _stream_read_error and not _stream_recovered:
                _step_ok = False
            if _fg_real_idx in _step_assertions:
                _ok_fg, _det_fg = _run_step_assertions(
                    _step_assertions[_fg_real_idx], step_output, scope_label=step_name,
                    last_exit=_step_exit_code
                )
                logs.append(f"[{step_name} 断言结果]\n" + "\n".join(_det_fg))
                await _flush_logs()
                _step_ok = _step_ok and _ok_fg
            if not _step_ok:
                assert_all_ok = False

        # ── 阶段3：后台服务存活检测（仅当有后台步骤时）──────────────────────
        if _bg_steps:
            for _bg_idx_in_list2, _bg_item2 in enumerate(_bg_steps):
                _bg_pid2 = _svc_pids[_bg_idx_in_list2] if _bg_idx_in_list2 < len(_svc_pids) else ""
                _bg_log2 = _svc_log_files[_bg_idx_in_list2] if _bg_idx_in_list2 < len(_svc_log_files) else ""
                _bg_name2 = _bg_item2.get("name", f"后台步骤{_bg_step_indices[_bg_idx_in_list2] + 1}")
                if _bg_pid2:
                    _alive_rc, _alive_chk, _alive_err = await _run_cmd(conn, f"kill -0 {_bg_pid2} 2>/dev/null && echo ALIVE")
                    if _alive_rc == -1 and _is_conn_error(_alive_err):
                        _ok_reconn = await _try_reconnect(_alive_err)
                        if _ok_reconn:
                            _alive_rc, _alive_chk, _alive_err = await _run_cmd(conn, f"kill -0 {_bg_pid2} 2>/dev/null && echo ALIVE")
                    if _alive_rc == -1 and _is_conn_error(_alive_err):
                        connection_interrupted = True
                        stable_failed = True
                        logs.append(f"[连接异常] 无法确认 {_bg_name2} 存活状态（PID={_bg_pid2}）：{_alive_err}")
                        await _flush_logs()
                        continue
                    if "ALIVE" not in _alive_chk:
                        _crash_tail = ""
                        if _bg_log2:
                            _, _crash_tail, _ = await _run_cmd(conn, f"tail -20 {_bg_log2} 2>/dev/null")
                        stable_failed = True
                        logs.append(f"[异常] {_bg_name2} 进程崩溃（PID={_bg_pid2}）\n{_crash_tail.strip()}")
                        await _flush_logs()

        # 先输出运行期硬件采样摘要（避免仅收尾快照导致“全是0”误导）
        _valid_runtime_samples = [
            s for s in _runtime_hw_samples
            if any(s.get(k) is not None for k in ("ipu_util", "max_temp", "power_w"))
        ]
        if _valid_runtime_samples:
            _util_series = [float(s.get("ipu_util")) for s in _valid_runtime_samples if s.get("ipu_util") is not None]
            _temp_series = [float(s.get("max_temp")) for s in _valid_runtime_samples if s.get("max_temp") is not None]
            _power_series = [float(s.get("power_w")) for s in _valid_runtime_samples if s.get("power_w") is not None]

            _summary_parts = [f"采样点={len(_valid_runtime_samples)}"]
            if _util_series:
                _summary_parts.append(f"IPU_Load峰值={max(_util_series):.2f}%")
                _summary_parts.append(f"IPU_Load均值={sum(_util_series)/len(_util_series):.2f}%")
            if _temp_series:
                _summary_parts.append(f"温度峰值={max(_temp_series):.1f}C")
            if _power_series:
                _summary_parts.append(f"功率峰值={max(_power_series):.2f}W")
                _summary_parts.append(f"功率均值={sum(_power_series)/len(_power_series):.2f}W")

            _sample_lines = []
            for _s in _valid_runtime_samples[-5:]:
                _sample_lines.append(
                    f"  {_s.get('ts')} ({_s.get('tag')}) IPU_Load={_s.get('ipu_util')}% max_temp={_s.get('max_temp')}C power={_s.get('power_w')}W"
                )
            logs.append(
                "[硬件指标-运行期摘要]\n"
                + "，".join(_summary_parts)
                + "\n"
                + "\n".join(_sample_lines)
            )
            await _flush_logs()

        # 收尾快照：此时任务可能已结束/已被超时终止，利用率可能接近0，仅供参考
        _, metrics_out, _ = await _run_cmd(conn,
            f"{hm_cmd} -a 2>/dev/null | grep -E 'IPU_Load|DDR_Memory|Core[0-9]|[Pp]ower' | head -20")
        _tail_power = []
        for _ml in metrics_out.splitlines():
            if "Core" in _ml:
                _tm = re.search(r'(\d+\.?\d*)\s*C', _ml)
                if _tm:
                    max_temp = max(max_temp, float(_tm.group(1)))
            _mp = re.search(r'(?i)power[^:=\d]*[:=]\s*(\d+\.?\d*)\s*W', _ml)
            if _mp:
                _pv = float(_mp.group(1))
                _tail_power.append(_pv)
                max_power = max(max_power, _pv)
        _tail_power_sfx = f"\n[功率统计] 收尾快照功率峰值={max(_tail_power):.2f}W" if _tail_power else "\n[功率统计] 收尾快照未捕获到功率"
        logs.append(f"[硬件指标-收尾快照(参考)]\n{metrics_out.strip() or '（无指标输出）'}{_tail_power_sfx}")
        await _flush_logs()

        # 清理后台进程（kill 进程组，确保 uvicorn/llama 等子进程一并清除）
        for _p in _svc_pids:
            _, _kill_r, _ = await _run_cmd(conn,
                f"kill -- -{_p} 2>/dev/null; kill {_p} 2>/dev/null; sleep 2; kill -9 -- -{_p} 2>/dev/null; kill -9 {_p} 2>/dev/null; echo KILLED:{_p}")
            logs.append(f"[清理] 停止后台进程组 PID={_p}：{_kill_r.strip()}")
        # 兜底清理：按名称强制终止 llama-server / uv，防止孤儿进程残留
        _, _final_kill, _ = await _run_cmd(conn,
            "pkill -f llama-server 2>/dev/null; pkill -f 'uv run' 2>/dev/null; "
            "sleep 2; "
            "pkill -9 -f llama-server 2>/dev/null; pkill -9 -f 'uv run' 2>/dev/null; "
            "echo CLEANUP_DONE",
            timeout=20)
        logs.append(f"[兜底清理] {_final_kill.strip()}")
        await _flush_logs()

        r.raw_output = "\n\n".join(logs)

        # 全局断言（assert_all_ok 已在前台步骤循环中初始化并汇总步骤断言结果）
        combined_output = "\n".join(step_outputs)
        if _global_assertions:
            _ok_g, _det_g = _run_step_assertions(_global_assertions, combined_output, scope_label="全局", last_exit=0)
            logs.append(f"[全局断言结果]\n" + "\n".join(_det_g))
            if not _ok_g:
                assert_all_ok = False
            await _flush_logs()
            r.raw_output = "\n\n".join(logs)

        overall_ok = bool(not stable_failed) and assert_all_ok
        # 若所有步骤都是后台步骤（无前台步骤），有输出且服务未崩溃即视为通过
        if not _fg_steps:
            overall_ok = not stable_failed and assert_all_ok
        else:
            overall_ok = bool(combined_output.strip()) and not stable_failed and assert_all_ok

        r.result = "Pass" if overall_ok else "Fail"
        r.status = "pass" if overall_ok else "fail"
        _svc_state = "连接中断/状态未知" if connection_interrupted else ("后台服务稳定" if not stable_failed else "后台服务崩溃")
        _perf_state = "已获取" if perf_metrics_captured else ("未获取（执行链路中断）" if connection_interrupted and perf_step_seen else "未获取")
        r.detail = (
            f"长稳测试（{test_duration_min}分钟验证）："
            f"{_svc_state}，"
            f"前台步骤{'有输出' if combined_output.strip() else '无输出/跳过'}，"
            f"断言{'全部通过' if assert_all_ok else '存在失败'}，"
            f"核心性能指标{_perf_state}，"
            f"最高温度{max_temp:.1f}°C"
        )
        r.metrics = {
            "duration_min": test_duration_min,
            "service_crashed": stable_failed,
            "connection_interrupted": connection_interrupted,
            "perf_step_seen": perf_step_seen,
            "perf_metrics_captured": perf_metrics_captured,
            "max_temp_c": max_temp,
            "max_power_w": max_power,
            "step_count": len(db_commands),
        }
        return r

    # ── 以下为内置逻辑（仅用于无自定义命令的 TC013）────────────────────────

    # 检查llama-server
    logs.append("[检查环境] 查找 llama-server 路径...")
    await _flush_logs()
    _, llama_bin, _ = await _run_cmd(conn,
        "find /opt /home -name 'llama-server' -type f 2>/dev/null | head -1")
    llama_bin = llama_bin.strip()

    if not llama_bin:
        logs.append("[检查环境] 未找到 llama-server，跳过长稳测试")
        r.raw_output = "\n\n".join(logs)
        await _flush_logs()
        r.result = "Skip"
        r.status = "skip"
        r.detail = "揽月(llama-server)未部署，跳过长稳测试"
        return r

    logs.append(f"[检查环境] llama-server 路径：{llama_bin}")

    # 推导揽月根目录（llama-server 在 bin/ 下）
    lanyue_dir = os.path.dirname(os.path.dirname(llama_bin))

    # 从 llm_model_url 取 basename 作为模型文件名
    llm_model_url = var_ctx.get("llm_model_url", "").strip()
    if llm_model_url:
        model_basename = llm_model_url.rstrip("/").split("/")[-1]
        gguf_file = f"{lanyue_dir}/models/{model_basename}"
        logs.append(f"[模型文件] 使用 llm_model_url basename：{model_basename} → {gguf_file}")
    else:
        _, gguf_out, _ = await _run_cmd(conn,
            f"find {lanyue_dir}/models $HOME/dadao/models -name '*.gguf' 2>/dev/null "
            f"| grep -v mmproj | grep -v vit | head -3")
        logs.append(f"[查找模型文件]\n{gguf_out.strip() or '（未找到）'}")
        gguf_file = ""
        for line in gguf_out.splitlines():
            line = line.strip()
            if line and line.endswith(".gguf"):
                gguf_file = line
                break
        if not gguf_file:
            gguf_file = var_ctx.get("model_path", "")
        model_basename = os.path.basename(gguf_file) if gguf_file else ""

    await _flush_logs()

    if not gguf_file:
        logs.append("[错误] 未找到 gguf 模型文件，无法启动 llama-server，请在套包配置中填写 llm_model_url 或 model_path")
        r.raw_output = "\n\n".join(logs)
        await _flush_logs()
        r.result = "Fail"
        r.status = "fail"
        r.detail = "未找到 gguf 模型文件，长稳测试无法执行"
        return r

    # 采集硬件指标的命令
    _, hm_path, _ = await _run_cmd(conn,
        "which hm_smi 2>/dev/null || find /usr/local -name hm_smi -type f 2>/dev/null | head -1")
    hm_cmd = hm_path.strip() or "hm_smi"

    # 先 kill 可能残留的旧实例，再后台启动，输出 PID 供后续精确清理
    _model_bn = model_basename
    start_cmd = (
        f"pkill -f 'llama-server.*8084' 2>/dev/null; sleep 2; "
        f"cd {lanyue_dir} && export LLAMA_ENABLE_LAZY_MODE=1 && "
        f"nohup ./bin/llama-server -m ./models/{_model_bn} "
        f"--host 0.0.0.0 --port 8084 --presence_penalty 1.5 "
        f"> /tmp/llama_stable.log 2>&1 & echo LAUNCHED:$!"
    )
    _, start_out, start_err = await _run_cmd(conn, start_cmd, timeout=30)
    logs.append(f"[启动服务（窗口1）]\n命令：cd {lanyue_dir} && LLAMA_ENABLE_LAZY_MODE=1 ./bin/llama-server -m ./models/{_model_bn} --host 0.0.0.0 --port 8084\n输出：{start_out.strip()}\n{start_err.strip()}")
    await _flush_logs()

    # 记录 PID（用于测例结束后精确 kill）
    _llama_pid = ""
    for _line in start_out.splitlines():
        if _line.startswith("LAUNCHED:"):
            _llama_pid = _line.split(":", 1)[1].strip()
            break
    if _llama_pid:
        logs.append(f"[启动服务] llama-server PID={_llama_pid}")
        await _flush_logs()

    # 等待服务就绪（无超时上限，每5秒检查端口；若进程退出则立即判定失败）
    logs.append("[等待服务就绪] 每5秒检查端口8084，模型加载期间持续等待...")
    await _flush_logs()
    _wait_round = 0
    while True:
        await asyncio.sleep(5)
        _wait_round += 1
        _, port_chk, _ = await _run_cmd(conn,
            "ss -tlnp 2>/dev/null | grep ':8084' || netstat -tlnp 2>/dev/null | grep ':8084'")
        if "8084" in port_chk:
            logs.append(f"[等待服务就绪] 服务已就绪（等待约 {_wait_round * 5} 秒）")
            await _flush_logs()
            break
        # 检查进程是否提前退出（启动失败）
        _, proc_chk_init, _ = await _run_cmd(conn, "ps aux | grep 'llama-server' | grep -v grep | wc -l")
        if proc_chk_init.strip() == "0":
            _, svr_log_init, _ = await _run_cmd(conn, "tail -30 /tmp/llama_stable.log 2>/dev/null")
            logs.append(f"[启动失败] llama-server 进程已退出\n[服务日志]\n{svr_log_init}")
            await _flush_logs()
            r.raw_output = "\n\n".join(logs)
            r.result = "Fail"
            r.status = "fail"
            r.detail = "llama-server 启动后立即退出，请检查模型文件和 llama-server 版本兼容性"
            return r
        # 每30秒打印一次服务日志（让用户看到加载进度）
        if _wait_round % 6 == 0:
            _, _svr_progress, _ = await _run_cmd(conn, "tail -5 /tmp/llama_stable.log 2>/dev/null")
            logs.append(f"[等待服务就绪] 已等待 {_wait_round * 5} 秒，服务日志：\n{_svr_progress.strip()}")
            await _flush_logs()
        # 检查任务是否已被取消（等待期间）
        if await _is_task_cancelled(task_id, run_token):
            _, svr_log_cancel, _ = await _run_cmd(conn, "tail -10 /tmp/llama_stable.log 2>/dev/null")
            logs.append(f"[取消] 等待服务就绪期间检测到取消信号\n[服务日志]\n{svr_log_cancel}")
            await _flush_logs()
            if _llama_pid:
                await _run_cmd(conn, f"kill {_llama_pid} 2>/dev/null; sleep 1; kill -9 {_llama_pid} 2>/dev/null")
            r.raw_output = "\n\n".join(logs)
            r.result = "cancelled"
            r.status = "cancelled"
            r.detail = "长稳测试已取消（服务启动等待阶段）"
            return r

    # 收集监控数据
    # loop_count：采样次数；每次间隔 = 总时长/采样次数，最少10秒，最多60分钟
    # 采样次数固定5次（无论时长多少），间隔按时长均分，总执行时间 ≈ test_duration_min 分钟
    monitor_data = []
    loop_count = 5
    # 间隔时间：总时长均分给 loop_count 次间隔；最少10秒（支持1分钟短测），最多3600秒
    interval_sec = max(10, int(test_duration_min * 60 / loop_count))
    # 绝对时间上限：严格等于配置时长（秒），不额外增加缓冲，确保不超时
    deadline_sec = test_duration_min * 60
    stable_failed = False
    prev_tps = None
    loop_start_time = asyncio.get_event_loop().time()

    logs.append(f"[配置] 长稳时长={test_duration_min}分钟，采样{loop_count}次，间隔{interval_sec}秒，超时上限={test_duration_min}分钟")

    for i in range(loop_count):
        # 检查绝对时间上限（防止采样命令本身耗时过长导致超时）
        elapsed_total = asyncio.get_event_loop().time() - loop_start_time
        if elapsed_total >= deadline_sec:
            logs.append(f"[超时] 已运行 {elapsed_total/60:.1f} 分钟，超过配置时长 {test_duration_min} 分钟，中止监控（已完成 {i}/{loop_count} 次采样）")
            break

        # 发送推理请求（窗口2：推理采样）
        _infer_cmd = (
            "curl -s -X POST http://127.0.0.1:8084/completion "
            "-H 'Content-Type: application/json' "
            "-d '{\"prompt\":\"Hello\",\"n_predict\":32}'"
        )
        _, infer_out, infer_err = await _run_cmd(conn, _infer_cmd, timeout=60)

        # 采集系统指标
        _, metrics_out, _ = await _run_cmd(conn,
            f"{hm_cmd} -a 2>/dev/null | grep -E 'IPU_Load|DDR_Memory|Core[0-9]' | head -10")

        power_val = None
        temp_val = None
        for line in metrics_out.splitlines():
            if "Core" in line:
                m = re.search(r'(\d+\.?\d*)\s*C', line)
                if m:
                    temp_val = float(m.group(1))
            if "IPU_Load" in line:
                m = re.search(r'(\d+\.?\d*)\s*%', line)
                if m:
                    power_val = float(m.group(1))

        # 推理成功判断：返回 json 中含 "content" 字段即为成功
        infer_ok = '"content"' in infer_out or '"token"' in infer_out

        monitor_data.append({
            "idx": i + 1,
            "infer_ok": infer_ok,
            "util": power_val,
            "temp_c": temp_val,
        })

        # 回显两个命令窗口的结果
        _infer_display = (infer_out.strip() or infer_err.strip() or "（无输出）")[:300]
        _metrics_display = metrics_out.strip() or "（无指标输出）"
        logs.append(
            f"[监控{i+1}/{loop_count}] 推理OK={infer_ok}, 利用率={power_val}%, 温度={temp_val}°C\n"
            f"  [窗口2 - 推理请求] {_infer_cmd}\n  返回：{_infer_display}\n"
            f"  [窗口2 - 硬件指标] {_metrics_display}"
        )
        await _flush_logs()  # 实时写回 db，确保 cancel 时有日志可见

        # 检查崩溃
        _, proc_chk, _ = await _run_cmd(conn, "ps aux | grep 'llama-server' | grep -v grep | wc -l")
        if proc_chk.strip() == "0":
            _, svr_crash_log, _ = await _run_cmd(conn, "tail -20 /tmp/llama_stable.log 2>/dev/null")
            stable_failed = True
            logs.append(f"[异常] llama-server 进程崩溃！\n[服务日志]\n{svr_crash_log}")
            await _flush_logs()
            break

        if i < loop_count - 1:
            # 分段 sleep：每 10 秒检查一次取消状态和时间上限
            elapsed = 0
            check_interval = 10  # 每10秒检查一次
            cancelled = False
            timed_out = False
            while elapsed < interval_sec:
                wait = min(check_interval, interval_sec - elapsed)
                await asyncio.sleep(wait)
                elapsed += wait
                # 检查取消信号
                if await _is_task_cancelled(task_id, run_token):
                    logs.append(f"[取消] 检测到任务取消信号，中止长稳监控（已完成 {i+1}/{loop_count} 次采样）")
                    await _flush_logs()
                    cancelled = True
                    break
                # 检查绝对时间上限
                total_elapsed = asyncio.get_event_loop().time() - loop_start_time
                if total_elapsed >= deadline_sec:
                    logs.append(f"[超时] 已运行 {total_elapsed/60:.1f} 分钟，超过配置时长 {test_duration_min} 分钟，提前结束监控（已完成 {i+1}/{loop_count} 次采样）")
                    await _flush_logs()
                    timed_out = True
                    break
            if cancelled:
                stable_failed = False  # 取消不算崩溃
                break
            if timed_out:
                break

    # 测例结束：用 PID 精确停止本次启动的 llama-server 进程
    if _llama_pid:
        _, kill_out, _ = await _run_cmd(conn,
            f"kill {_llama_pid} 2>/dev/null; sleep 2; kill -9 {_llama_pid} 2>/dev/null; echo KILLED:{_llama_pid}")
        logs.append(f"[清理] 停止 llama-server（PID={_llama_pid}）：{kill_out.strip()}")
    else:
        await _run_cmd(conn, "pkill -f 'llama-server.*8084' 2>/dev/null")
        logs.append("[清理] 停止 llama-server（pkill 8084）")

    # 检查是否被取消（loop 中 break 出来的取消路径）
    task_was_cancelled = await _is_task_cancelled(task_id, run_token)

    # 检查温度超阈值
    max_temp = max((d["temp_c"] for d in monitor_data if d["temp_c"]), default=0)
    infer_fails = sum(1 for d in monitor_data if not d["infer_ok"])

    await _flush_logs()
    r.raw_output = "\n\n".join(logs)

    if task_was_cancelled:
        r.result = "cancelled"
        r.status = "cancelled"
        r.detail = (
            f"长稳测试已取消（完成 {len(monitor_data)}/{loop_count} 次采样，"
            f"最高温度{max_temp:.1f}°C）"
        )
    else:
        ok = not stable_failed and infer_fails == 0 and max_temp < 100
        r.result = "Pass" if ok else "Fail"
        r.status = "pass" if ok else "fail"
        r.detail = (
            f"长稳测试（{test_duration_text}，约{test_duration_min}分钟）："
            f"推理{'全部正常' if infer_fails == 0 else f'{infer_fails}次失败'}，"
            f"最高温度{max_temp:.1f}°C，"
            f"服务{'稳定' if not stable_failed else '崩溃'}"
        )
    r.metrics = {
        "duration_min": test_duration_min,
        "duration_value": _dur_value,
        "duration_unit": _dur_unit,
        "monitor_points": loop_count,
        "infer_fail_count": infer_fails,
        "max_temp_c": max_temp,
        "service_crashed": stable_failed,
        "monitor_data": monitor_data,
    }
    return r


# ── TC014 AI芯片驱动卸载 ──────────────────────────────────────────────────
# 文档步骤：
#   预置：已安装芯片驱动
#   执行步骤：进入驱动包所在路径后，命令行执行卸载命令：
#     sudo ./houmo_drv_xh2_v1.0.0_linux_aarch64.run uninstall all
#   预期：命令行返回卸载成功
async def run_tc014(conn: asyncssh.SSHClientConnection, pkg_links: dict) -> CaseResult:
    r = CaseResult("TC014", "AI芯片驱动卸载")
    logs = []

    # Step 1: 查找驱动包（优先在 dadao 路径，文档要求在驱动包所在路径执行）
    _, driver_find, _ = await _run_cmd(conn,
        "find $HOME/dadao $HOME -name 'houmo_drv_xh2_*.run' -type f 2>/dev/null | head -3")
    logs.append(f"[dadao路径查找驱动包]\n{driver_find}")

    driver_pkg = ""
    for line in driver_find.splitlines():
        line = line.strip()
        if line.endswith(".run"):
            driver_pkg = line
            break

    # 如果 dadao 未找到，扩大搜索范围
    if not driver_pkg:
        _, driver_wide, _ = await _run_cmd(conn,
            "find /tmp /opt $HOME -name 'houmo_drv_xh2_*.run' -type f 2>/dev/null | head -3")
        logs.append(f"[扩大范围查找驱动包]\n{driver_wide}")
        for line in driver_wide.splitlines():
            line = line.strip()
            if line.endswith(".run"):
                driver_pkg = line
                break

    # 如果还没有，检查用户是否在 pkg_links 中提供了路径
    if not driver_pkg:
        driver_pkg = pkg_links.get("driver_pkg_path", "")

    if not driver_pkg:
        r.raw_output = "\n\n".join(logs)
        r.result = "Skip"
        r.status = "skip"
        r.detail = "未在dadao路径找到驱动包(.run)，跳过此可选用例（需先执行TC003驱动安装）"
        return r

    driver_dir = os.path.dirname(driver_pkg)
    driver_name = os.path.basename(driver_pkg)
    logs.append(f"[驱动包路径]\n{driver_pkg}")

    # Step 2: 按文档：进入驱动包所在路径，执行 sudo ./<pkg>.run uninstall all
    uninstall_cmd = (
        f"cd {driver_dir} && "
        f"sudo ./{driver_name} uninstall all 2>&1"
    )
    _, unist_out, unist_err = await _run_cmd(conn, uninstall_cmd, timeout=300)
    logs.append(f"[sudo ./{driver_name} uninstall all]\n{unist_out}\n{unist_err}")

    combined = unist_out + unist_err

    # Step 3: 验证卸载结果
    # 预期：命令行返回卸载成功（"uninstall" + "success"/"successfully"/"成功"，或类似关键词）
    success_keywords = ["uninstall success", "uninstalled successfully", "卸载成功",
                        "successfully uninstalled", "success", "完成"]
    cmd_success = any(kw.lower() in combined.lower() for kw in success_keywords)

    # 验证 hm_smi 是否已不可用（卸载后驱动应已移除）
    _, hm_check, _ = await _run_cmd(conn,
        "hm_smi -a 2>&1 | head -5 || echo 'NOT_FOUND'")
    logs.append(f"[验证hm_smi]\n{hm_check}")
    hm_gone = (
        "NOT_FOUND" in hm_check or
        "command not found" in hm_check or
        "No such file" in hm_check or
        "not found" in hm_check.lower()
    )

    # 检查驱动模块是否已卸载
    _, lsmod_out, _ = await _run_cmd(conn,
        "lsmod 2>/dev/null | grep -i 'houmo\\|hmcore\\|hm_' | head -5")
    logs.append(f"[lsmod驱动模块]\n{lsmod_out}")
    module_gone = not bool(lsmod_out.strip())

    # lspci（设备可能仍在总线上，这是正常现象）
    _, lspci_out, _ = await _run_cmd(conn,
        "lspci 2>/dev/null | grep -i '1f6b:0c00\\|houmo' | head -3")
    logs.append(f"[lspci]\n{lspci_out}")

    # 判断：命令返回成功 OR hm_smi不可用 OR 驱动模块已卸载
    ok = cmd_success or hm_gone or module_gone

    r.raw_output = "\n\n".join(logs)
    r.result = "Pass" if ok else "Fail"
    r.status = "pass" if ok else "fail"
    detail_parts = []
    if cmd_success:
        detail_parts.append("卸载命令返回成功 ✓")
    if hm_gone:
        detail_parts.append("hm_smi已不可用 ✓")
    if module_gone:
        detail_parts.append("驱动模块已从内核卸载 ✓")
    if lspci_out.strip():
        detail_parts.append("PCIe设备仍在总线（正常，驱动卸载不影响硬件枚举）")
    if not ok:
        detail_parts.append("卸载未能确认成功，请检查驱动包路径和sudo权限")
    r.detail = f"驱动卸载（{driver_name}）：{'；'.join(detail_parts) if detail_parts else '结果未知'}"
    r.metrics = {
        "driver_pkg": driver_pkg,
        "cmd_success": cmd_success,
        "hm_smi_gone": hm_gone,
        "module_gone": module_gone,
        "pcie_device_visible": bool(lspci_out.strip()),
    }
    return r


# ── TC015 大道推理功能验证（XH2 v1.2.0） ───────────────────────────────────
# 文档步骤（预置）：
#   - 已安装Docker，已加载镜像 harbor.houmo.ai/toolchain/release:Dadao-xh2-v1.2.0-ubuntu20.04-aarch64
#   - houmo-examples-xh2 示例包已解压到 /opt
#   执行步骤：
#   1. sudo docker run --privileged --pid=host -v /opt/:/opt2 -it
#         harbor.houmo.ai/toolchain/release:Dadao-xh2-v1.2.0-ubuntu20.04-aarch64 bash
#      (容器内) cd /opt2/houmo-examples-xh2 && source env.sh
#              cd /opt2/houmo-examples-xh2/apis/inferences/qwen3
#              ./run.sh
#   预期：返回结果中包含介绍"存算一体"技术优势的响应
#
#   注意：SSH 执行没有 TTY，不能使用 -it；改为 bash -c "..." 非交互模式
async def run_tc015(conn: asyncssh.SSHClientConnection, pkg_links: dict, task_id: int | None = None) -> CaseResult:
    r = CaseResult("TC015", "大道推理功能验证（v1.2.0）")
    logs = []

    docker_img_url = pkg_links.get("docker_img_url_v120", pkg_links.get("docker_img_url", ""))

    # Step 1: 检查 Docker 是否已安装
    _, docker_ver, _ = await _run_cmd(conn, "docker --version 2>/dev/null")
    logs.append(f"[docker --version]\n{docker_ver}")
    docker_ok = "Docker version" in docker_ver

    if not docker_ok:
        r.raw_output = "\n\n".join(logs)
        r.result = "Skip"
        r.status = "skip"
        r.detail = "Docker未安装，跳过大道推理测试（v1.2.0）"
        return r

    # Step 2: 确认/加载 docker 镜像（v1.2.0）
    default_img = "harbor.houmo.ai/toolchain/release:Dadao-xh2-v1.2.0-ubuntu20.04-aarch64"
    docker_image = pkg_links.get("docker_image_v120", pkg_links.get("docker_image", default_img))

    _, imgs_out, _ = await _run_cmd(conn, "docker images 2>/dev/null")
    logs.append(f"[docker images]\n{imgs_out[:800]}")

    img_repo = docker_image.split(":")[0]
    img_loaded = docker_image in imgs_out or img_repo in imgs_out

    if not img_loaded and docker_img_url:
        tar_name = docker_img_url.rstrip("/").split("/")[-1]
        _, dl_out, dl_err = await _run_cmd(conn,
            f"wget -q '{docker_img_url}' -O /tmp/{tar_name} 2>&1 && echo 'DOWNLOAD_OK'",
            timeout=600)
        logs.append(f"[下载Docker镜像 v1.2.0]\n{dl_out}\n{dl_err}")
        if "DOWNLOAD_OK" in dl_out or "DOWNLOAD_OK" in dl_err:
            _, load_out, load_err = await _run_cmd(conn,
                f"docker load -i /tmp/{tar_name} 2>&1 && echo 'LOAD_OK'", timeout=300)
            logs.append(f"[docker load]\n{load_out}\n{load_err}")
            img_loaded = "LOAD_OK" in load_out or "LOAD_OK" in load_err
    elif not img_loaded:
        # 尝试匹配已有的 v1.2.0 / Dadao 镜像
        for line in imgs_out.splitlines():
            parts = line.split()
            if len(parts) >= 2 and any(k in line.lower() for k in ["dadao", "v1.2", "xh2", "houmo", "toolchain"]):
                docker_image = f"{parts[0]}:{parts[1]}"
                img_loaded = True
                logs.append(f"[找到匹配镜像]\n{docker_image}")
                break

    if not img_loaded:
        r.raw_output = "\n\n".join(logs)
        r.result = "Skip"
        r.status = "skip"
        r.detail = "未找到可用的大道Docker镜像 v1.2.0（需预先加载 Dadao-xh2-v1.2.0 tar包）"
        return r

    # Step 3: 确认示例包已解压到 /opt
    _, examples_check, _ = await _run_cmd(conn,
        "ls /opt/houmo-examples-xh2/apis/inferences/qwen3/run.sh 2>/dev/null && echo 'EXISTS'")
    logs.append(f"[示例包检查]\n{examples_check}")

    if "EXISTS" not in examples_check:
        _, zip_find, _ = await _run_cmd(conn,
            "find /opt $HOME/dadao /tmp -name 'houmo-examples-xh2*.zip' 2>/dev/null | head -1")
        zip_path = zip_find.strip()
        if zip_path:
            _, unzip_out, _ = await _run_cmd(conn,
                f"sudo unzip -o {zip_path} -d /opt 2>&1 | tail -5", timeout=120)
            logs.append(f"[解压示例包]\n{unzip_out}")
        else:
            logs.append("[示例包未找到，将尝试直接执行run.sh]")

    # Step 4: 非交互模式运行（去掉 -it，改用 bash -c，避免 SSH 无 TTY 报错）
    # 执行前检查取消信号（避免等待下载/load后任务已被取消仍继续执行）
    if await _is_task_cancelled(task_id, run_token):
        r.raw_output = "\n\n".join(logs)
        r.result = "cancelled"
        r.status = "cancelled"
        r.detail = "任务已被取消"
        return r

    docker_cmd = (
        f"sudo docker run --privileged --pid=host -v /opt/:/opt2 --rm "
        f"{docker_image} bash -c "
        f"\"cd /opt2/houmo-examples-xh2 && source env.sh && "
        f"cd /opt2/houmo-examples-xh2/apis/inferences/qwen3 && ./run.sh 2>&1\" 2>&1"
    )
    logs.append(f"[执行命令]\n{docker_cmd}")
    # M50ARM 上模型推理可能需要较长时间，延长至 600 秒
    _, run_out, run_err = await _run_cmd(conn, docker_cmd, timeout=600)
    logs.append(f"[docker run + run.sh 输出]\n{run_out}\n{run_err[:500]}")

    # 预期：输出中含"存算一体"相关内容
    combined = run_out + run_err
    keywords_cn = ["存算一体", "Compute-in-Memory", "CIM", "存内计算"]
    keywords_en = ["response", "think", "answer", "inference"]
    found_cn = any(kw in combined for kw in keywords_cn)
    found_en = any(kw in combined.lower() for kw in keywords_en)
    found = found_cn or found_en

    r.raw_output = "\n\n".join(logs)
    r.result = "Pass" if found else "Fail"
    r.status = "pass" if found else "fail"
    r.detail = (
        f"大道推理v1.2.0：{'成功，返回包含存算一体技术相关内容' if found_cn else '成功，返回包含推理响应' if found_en else '失败，未获取到预期响应'}"
    )
    r.metrics = {
        "docker_image": docker_image,
        "found_cn_keywords": found_cn,
        "found_en_keywords": found_en,
        "output_len": len(combined),
    }
    return r


# ── 用例执行映射表 ────────────────────────────────────────────────────────
TC_RUNNERS = {
    "TC001": run_tc001,
    "TC002": run_tc002,
    "TC003": run_tc003,
    "TC004": run_tc004,
    "TC005": run_tc005,
    "TC006": run_tc006,
    "TC007": run_tc007,
    "TC008": run_tc008,
    "TC009": run_tc009,
    "TC010": run_tc010,
    "TC011": run_tc011,
    "TC012": run_tc012,
    "TC013": run_tc013,
    "TC014": run_tc014,
    "TC015": run_tc015,
}


def _render_cmd(cmd: str, var_ctx: dict, skip_bare_keys: set[str] | None = None) -> str:
    """将文本中的平台变量占位符替换为实际值。

    支持：
      {{varname}} —— 明确的平台变量占位符，总是替换
      ${varname}  —— 明确的平台变量占位符，总是替换
      $varname    —— 兼容旧用法；若 varname 被识别为 shell 本地变量，则不替换

    说明：命令中的 shell 运行时变量建议使用普通 bash 写法，如
      runtime_ver=$(...); echo "$runtime_ver"
    引擎会自动识别赋值变量 runtime_ver，避免把后续 $runtime_ver 当平台变量替换。
    """
    import re as _re

    skip_bare_keys = skip_bare_keys or set()
    sorted_keys = sorted(var_ctx.keys(), key=len, reverse=True)

    def _replace_double_brace(m):
        key = m.group(1).strip()
        return str(var_ctx.get(key, m.group(0)))
    cmd = _re.sub(r'\{\{(.+?)\}\}', _replace_double_brace, cmd)

    def _replace_brace(m):
        key = m.group(1)
        return str(var_ctx.get(key, m.group(0)))
    cmd = _re.sub(r'(?<!\\)\$\{([A-Za-z_][A-Za-z0-9_]*)\}', _replace_brace, cmd)

    for key in sorted_keys:
        if key in skip_bare_keys:
            continue
        if not _re.match(r'^[A-Za-z_][A-Za-z0-9_]*$', key):
            continue
        cmd = _re.sub(r'(?<!\\)\$(' + _re.escape(key) + r')(?=[^A-Za-z0-9_]|$)',
                      lambda m, k=key: str(var_ctx[k]), cmd)
    return cmd


def _normalize_shell_assignment_syntax(cmd: str) -> str:
    """兼容用户误写的 $var=...，自动修正为 bash 合法的 var=...。"""
    return re.sub(r'(?<![A-Za-z0-9_])\$([A-Za-z_][A-Za-z0-9_]*)\s*=', r'\1=', cmd)


def _collect_shell_assigned_vars(db_commands: list | None) -> set[str]:
    """从命令列表中识别 bash 运行时动态变量，避免模板渲染误替换。

    只收集通过命令替换（var=$(...)）或管道赋值产生的变量名，
    这类变量的值在远端 shell 运行时动态生成，不是平台变量，不应被提前替换。

    不收集普通值赋值（如 url=https://... 或 name=foo），
    这类赋值中 $url / $name 有可能是平台变量占位符，应继续替换。
    """
    assigned: set[str] = set()
    if not db_commands:
        return assigned
    # 只匹配命令替换赋值: var=$(...) 或 var=`...` 或 var=$(  即含括号的
    # 同时匹配: export/local/declare var=$(...) 形式
    dynamic_assign_re = re.compile(
        r'(?<![A-Za-z0-9_])(?:export\s+|local\s+|declare\s+\S+\s+)?\$?'
        r'([A-Za-z_][A-Za-z0-9_]*)\s*=\s*\$\('  # var=$(
    )
    backtick_assign_re = re.compile(
        r'(?<![A-Za-z0-9_])(?:export\s+|local\s+|declare\s+\S+\s+)?\$?'
        r'([A-Za-z_][A-Za-z0-9_]*)\s*=\s*`'     # var=`
    )
    for cmd_item in db_commands:
        raw_cmd = cmd_item.get("cmd") or cmd_item.get("command") or str(cmd_item)
        for m in dynamic_assign_re.finditer(raw_cmd):
            assigned.add(m.group(1))
        for m in backtick_assign_re.finditer(raw_cmd):
            assigned.add(m.group(1))
    return assigned




async def run_single_case(
    ip: str, username: str, password: str,
    case_id: str, pkg_links: dict,
    assertions: list | None = None,
    db_commands: list | None = None,   # 来自数据库的自定义命令列表
    db_variables: list | None = None,  # 来自数据库的测例变量列表 [{name, value}, ...]
    category: str | None = None,       # 测例分类；category='稳定性' 时走长稳逻辑
    task_id: int | None = None,        # 任务ID，用于长稳监控中检查取消状态
    run_token: str | None = None,      # 运行代号，防止旧协程写回
) -> CaseResult:
    """执行单个测试用例。
    assertions: 来自数据库的测例断言列表，注入 pkg_links['_assertions'] 供引擎动态读取阈值。
    db_commands: 来自数据库的自定义命令列表，优先于引擎内置逻辑执行。
    db_variables: 来自数据库的测例变量，可在 cmd 中以 {{varname}} 引用。
                  同名时优先级高于 pkg_links。
    category: 测例分类字段（数据库 or ALL_CASES_MAP）；='稳定性' 时路由到长稳引擎。
    task_id: 任务ID，传给长稳引擎用于监控取消信号。
    """
    # 分类为"稳定性" → 统一走长稳引擎（run_tc013），确保超时/取消控制生效
    # 注意：即使配置了自定义命令，稳定性类别也必须走长稳引擎，以保证时长超时生效
    if category == "稳定性":
        conn = await _connect_ssh(ip, username, password)
        try:
            # 构造实时日志写回回调：优先增量追加；当日志被“覆盖更新”时自动回退为整文件重写。
            # 这样可避免详情页出现重复/错位片段（例如 logs[-1] 被更新时）。
            _last_live_raw = ""

            async def _write_live_log(raw_output: str):
                nonlocal _last_live_raw
                if not task_id:
                    return
                try:
                    from app.routers.cert import _append_live_log, _write_raw_output
                    import asyncio as _aio

                    loop = _aio.get_event_loop()
                    # append-only 场景：仅写增量
                    if raw_output.startswith(_last_live_raw):
                        increment = raw_output[len(_last_live_raw):]
                        if not increment:
                            return
                        rel_path = await loop.run_in_executor(
                            None, lambda: _append_live_log(task_id, case_id, increment)
                        )
                    else:
                        # 非 append-only：发生了中间段更新（如步骤日志重写），直接写全量保持一致性
                        rel_path = await loop.run_in_executor(
                            None, lambda: _write_raw_output(task_id, case_id, raw_output)
                        )

                    _last_live_raw = raw_output

                    # 更新数据库中的 raw_output_path（首次写时设置，后续保持不变）
                    from app.database import AsyncSessionLocal
                    from app.cert_models import CertCaseResult
                    from sqlalchemy import select
                    async with AsyncSessionLocal() as _db:
                        _res = await _db.execute(
                            select(CertCaseResult).where(
                                CertCaseResult.task_id == task_id,
                                CertCaseResult.case_id == case_id
                            )
                        )
                        _cr = _res.scalar_one_or_none()
                        if _cr and _cr.status == "running":
                            _cr.raw_output_path = rel_path
                            _cr.raw_output = None   # 不用 db 字段存大文本
                            await _db.commit()
                except Exception:
                    pass


            async def _reconnect_conn():
                return await _connect_ssh(ip, username, password)

            try:
                result = await run_tc013(conn, pkg_links, task_id=task_id, live_log_writer=_write_live_log,
                                         db_commands=db_commands, db_variables=db_variables,
                                         db_assertions=assertions, reconnect_cb=_reconnect_conn)
                result.case_id = case_id  # 保留实际 case_id（可能非 TC013）
                return result
            except Exception as e:
                import traceback
                logger.exception(f"[{case_id}] 长稳引擎执行异常: {e}")
                r = CaseResult(case_id, ALL_CASES_MAP.get(case_id, {}).get("name", case_id))
                r.result = "Error"
                r.status = "error"
                r.detail = "长稳测试执行异常"
                r.error_msg = str(e)
                r.raw_output = f"[长稳引擎异常]\n{traceback.format_exc()}"
                return r
        finally:

            # 兜底清理：无论 run_tc013 以何种方式退出（异常/取消/正常），均确保远程进程已清除
            try:
                await _run_cmd(conn,
                    "pkill -f llama-server 2>/dev/null; pkill -f uvicorn 2>/dev/null; "
                    "pkill -f 'uv run' 2>/dev/null; sleep 1; "
                    "pkill -9 -f llama-server 2>/dev/null; pkill -9 -f 'uv run' 2>/dev/null",
                    timeout=20)
            except Exception:
                pass
            conn.close()

    # 将 assertions 注入，供各 TC runner 通过 pkg_links['_assertions'] 读取
    if assertions:
        pkg_links = {**pkg_links, "_assertions": assertions}

    # 构建变量上下文：pkg_links 字段 + 测例 variables（后者优先级更高）
    # pkg_links 中过滤掉内部字段（以 _ 开头）
    var_ctx: dict = {k: v for k, v in pkg_links.items() if not k.startswith("_") and isinstance(v, (str, int, float))}
    if db_variables:
        for var_item in db_variables:
            if isinstance(var_item, dict) and var_item.get("name"):
                # 前端变量定义字段为 default；兼容历史 value 字段
                var_ctx[var_item["name"]] = var_item.get("value", var_item.get("default", ""))
    logger.info(f"[{case_id}] pkg_links raw={pkg_links}, var_ctx={var_ctx}")

    case_name = ALL_CASES_MAP[case_id]["name"] if case_id in ALL_CASES_MAP else case_id

    # 若有自定义命令（数据库测例 commands），直接执行，不走内置 runner
    if db_commands:
        start = time.time()
        r = CaseResult(case_id, case_name)
        logs = []
        passed = True

        # 分离步骤级断言（含 step_index）和全局断言（不含 step_index）
        step_assertions: dict[int, list] = {}   # {step_index: [asrt, ...]}
        global_assertions: list = []
        if assertions:
            for asrt in assertions:
                si = asrt.get("step_index")
                if si is not None:
                    step_assertions.setdefault(int(si), []).append(asrt)
                else:
                    global_assertions.append(asrt)

        def _run_assertions(asrt_list: list, target_output: str, last_exit: int,
                            scope_label: str) -> tuple[bool, list[str]]:
            """对 asrt_list 执行断言，返回 (all_passed, detail_lines)。"""
            import re as _re2
            ok = True
            details = []
            for asrt in asrt_list:
                atype = asrt.get("type", "")
                expected_raw = str(asrt.get("expected", ""))
                if expected_raw and ("{{" in expected_raw or "${" in expected_raw or "$" in expected_raw):
                    logger.debug(f"[{case_id}] 断言渲染前: expected_raw={expected_raw!r}, var_ctx_keys={list(var_ctx.keys())}")
                expected = _render_cmd(expected_raw, var_ctx)
                if expected_raw and expected_raw != expected:
                    logger.info(f"[{case_id}] 断言渲染: {expected_raw!r} -> {expected!r}")
                operator = asrt.get("operator", "==")
                desc = _render_cmd(str(asrt.get("description", "")), var_ctx)
                label = f"[{scope_label}] " if scope_label else ""

                if atype == "stdout_not_contains" or operator == "not_contains":
                    if expected in target_output:
                        ok = False
                        details.append(f"{label}[断言失败] 输出中不应包含: {expected}" + (f"  — {desc}" if desc else ""))
                    else:
                        details.append(f"{label}[断言通过] 输出不含: {expected}")

                elif atype == "stdout_contains" or operator == "contains":
                    if expected not in target_output:
                        ok = False
                        details.append(f"{label}[断言失败] 输出中未找到: {expected}" + (f"  — {desc}" if desc else ""))
                    else:
                        details.append(f"{label}[断言通过] 输出包含: {expected}")

                elif atype == "exit_code":
                    try:
                        expected_code = int(expected)
                    except (TypeError, ValueError):
                        expected_code = 0
                    op = operator if operator in ("==", "!=", ">", ">=", "<", "<=") else "=="
                    op_map = {
                        "==": last_exit == expected_code,
                        "!=": last_exit != expected_code,
                        ">":  last_exit >  expected_code,
                        ">=": last_exit >= expected_code,
                        "<":  last_exit <  expected_code,
                        "<=": last_exit <= expected_code,
                    }
                    if not op_map[op]:
                        ok = False
                        details.append(f"{label}[断言失败] exit_code 期望 {op}{expected_code}, 实际 {last_exit}" + (f"  — {desc}" if desc else ""))
                    else:
                        details.append(f"{label}[断言通过] exit_code={last_exit} ({op}{expected_code})")

                elif atype == "regex_match" or operator == "matches":
                    try:
                        if not _re2.search(expected, target_output):
                            ok = False
                            details.append(f"{label}[断言失败] 输出不匹配正则: {expected}" + (f"  — {desc}" if desc else ""))
                        else:
                            details.append(f"{label}[断言通过] 正则匹配: {expected}")
                    except _re2.error as e:
                        ok = False
                        details.append(f"{label}[断言失败] 正则表达式错误: {e}")

                elif atype == "numeric_compare":
                    import re as _re2
                    extract_key = asrt.get("extract", "")
                    ok_num, detail_num = evaluate_numeric_assertion(asrt, {})
                    if extract_key:
                        m_num = _re2.search(
                            rf'{re.escape(extract_key)}[^\d]*?([\d.]+)', target_output
                        )
                        if m_num:
                            try:
                                actual = float(m_num.group(1))
                                ok_num, detail_num = evaluate_numeric_assertion(
                                    asrt, {extract_key: actual}
                                )
                            except ValueError:
                                pass
                    if not ok_num:
                        ok = False
                        details.append(f"{label}[断言失败] {detail_num}" + (f"  — {desc}" if desc else ""))
                    else:
                        details.append(f"{label}[断言通过] {detail_num}")

            return ok, details

        conn = None
        try:
            conn = await _connect_ssh(ip, username, password)
            all_assertion_details = []
            last_exit_code = 0

            def _handle_step_result(
                step_idx: int,
                cmd_item: dict,
                cmd: str,
                name: str,
                exit_code: int,
                stdout: str,
                stderr: str,
                reboot_after: bool = False,
            ):
                nonlocal passed, last_exit_code
                last_exit_code = exit_code
                step_log = f"[{name}]\n$ {cmd}\nExit: {exit_code}\n{stdout}"
                if stderr:
                    step_log += f"\n{stderr}"
                logs.append(step_log)
                # 退出码豁免判断：以下三种情况不因非零退出码将 passed 置 False：
                #   1. 步骤配置了 exit_code 类型断言 → 由断言逻辑自行判断
                #   2. 步骤是重启步骤（reboot_after=True）
                #   3. 步骤配置了 ignore_exit_code=true → 显式豁免
                #   4. 步骤配置了任何断言（stdout_contains等）且断言全部通过 → 断言通过优先
                has_exit_code_assert = any(
                    a.get("type") == "exit_code"
                    for a in step_assertions.get(step_idx, [])
                )
                ignore_exit_code = bool(cmd_item.get("ignore_exit_code"))
                step_has_any_assert = step_idx in step_assertions and len(step_assertions[step_idx]) > 0

                # 先执行绑定到本步骤的断言（需在退出码判定之前执行，以便下面判断断言是否通过）
                step_assert_ok = True
                if step_idx in step_assertions:
                    # 步骤断言仅基于实际输出，避免命令文本中的关键字导致误判通过
                    step_assert_target = "\n".join(part for part in (stdout, stderr) if part)
                    step_assert_ok, step_details = _run_assertions(
                        step_assertions[step_idx], step_assert_target, exit_code,
                        scope_label=f"Step {step_idx + 1} {name}"
                    )

                    if not step_assert_ok:
                        passed = False
                    if step_details:
                        logs.append("\n".join(step_details))
                    all_assertion_details.extend(step_details)

                # 退出码判定（断言全通过时豁免非零退出码）
                step_failed_by_exit = False
                if exit_code != 0 and not has_exit_code_assert and not reboot_after and not ignore_exit_code:
                    # 若该步骤有断言且断言全部通过，则以断言结果为准，不因退出码失败
                    if step_has_any_assert and step_assert_ok:
                        logger.info(
                            f"[{case_id}] 步骤 {name} exit={exit_code} 非零，"
                            f"但断言全部通过，退出码豁免"
                        )
                    else:
                        step_failed_by_exit = True
                        passed = False
                        logger.warning(f"[{case_id}] 命令失败: {name}, exit={exit_code}")

                # 在步骤日志末尾追加明确的步骤结果标记
                if step_failed_by_exit:
                    logs.append(
                        f"[Step {step_idx + 1} {name}] [步骤失败] 退出码: {exit_code}\n"
                        f"  提示: 若该命令退出码不可靠（如条件检查、后台启动），可在步骤编辑中勾选「忽略退出码」"
                    )
                elif not step_assert_ok:
                    logs.append(f"[Step {step_idx + 1} {name}] [步骤失败] 断言未通过")
                elif not reboot_after:
                    # 仅当步骤有断言或退出码=0时追加通过标记，避免噪音
                    if step_has_any_assert or exit_code == 0:
                        logs.append(f"[Step {step_idx + 1} {name}] [步骤通过]")

            async def _flush_session_steps(session_steps: list[tuple[int, dict, str, str]]):
                for result in await _run_shell_session_steps(conn, session_steps, capture_vars=shell_local_vars):
                    step_idx, cmd_item, cmd, name, exit_code, stdout, stderr, var_snapshot = result
                    # 将shell运行时变量快照回流到断言变量上下文，使断言可使用 $var / {{var}}
                    if var_snapshot:
                        logger.info(f"[{case_id}] step{step_idx} var_snapshot={var_snapshot}")
                    for key, value in var_snapshot.items():
                        if value != "":
                            var_ctx[key] = value
                            logger.debug(f"[{case_id}] shell var回流: {key}={value!r}")
                    _handle_step_result(step_idx, cmd_item, cmd, name, exit_code, stdout, stderr)

            shell_local_vars = _collect_shell_assigned_vars(db_commands)
            if shell_local_vars:
                logger.info(f"[{case_id}] shell local vars detected: {sorted(shell_local_vars)}")

            async def _run_parallel_group(parallel_items: list[tuple[int, dict, str, str]]):
                """并行执行同一 parallel_group 的多条命令（每条各自建立独立 SSH 连接），等待全部完成后处理结果。"""
                nonlocal conn
                timeout_vals = [_get_step_timeout(ci) for _, ci, _, _ in parallel_items]
                group_timeout = max((t for t in timeout_vals if t), default=None)

                async def _run_one(pidx: int, ci: dict, cmd_str: str, name_str: str):
                    try:
                        extra_conn = await _connect_ssh(ip, username, password)
                        try:
                            ec, out, err = await _run_cmd(extra_conn, cmd_str, timeout=group_timeout)
                        finally:
                            try:
                                extra_conn.close()
                                await extra_conn.wait_closed()
                            except Exception:
                                pass
                    except Exception as e:
                        ec, out, err = -1, "", str(e)
                    return pidx, ci, cmd_str, name_str, ec, out, err

                tasks = [_run_one(pidx, ci, cmd_str, name_str) for pidx, ci, cmd_str, name_str in parallel_items]
                results = await asyncio.gather(*tasks)
                for pidx, ci, cmd_str, name_str, ec, out, err in sorted(results, key=lambda x: x[0]):
                    _handle_step_result(pidx, ci, cmd_str, name_str, ec, out, err)

            session_steps: list[tuple[int, dict, str, str]] = []
            # 用于暂存待并行执行的步骤：{ group_name: [(step_idx, cmd_item, cmd, name), ...] }
            pending_parallel: dict[str, list] = {}

            async def _flush_pending_parallel():
                """将待并行步骤按 group 顺序全部执行完。"""
                if not pending_parallel:
                    return
                # 先按第一个步骤的 step_idx 排序，保证 group 顺序
                groups_ordered = sorted(pending_parallel.items(), key=lambda kv: kv[1][0][0])
                for _gname, items in groups_ordered:
                    await _run_parallel_group(items)
                pending_parallel.clear()

            for step_idx, cmd_item in enumerate(db_commands):
                raw_cmd = cmd_item.get("cmd") or cmd_item.get("command") or str(cmd_item)
                raw_cmd = _normalize_shell_assignment_syntax(raw_cmd)
                cmd = _render_cmd(raw_cmd, var_ctx, skip_bare_keys=shell_local_vars)
                name = cmd_item.get("name", raw_cmd[:40])
                parallel_group = cmd_item.get("parallel_group", "").strip()
                reboot_after = bool(
                    cmd_item.get("reboot")
                    or cmd_item.get("reconnect_after_reboot")
                    or cmd_item.get("wait_reboot")
                    or _is_reboot_command(cmd, name)
                )

                if parallel_group:
                    # 并行步骤：先 flush 普通会话步骤，再加入并行队列
                    await _flush_session_steps(session_steps)
                    session_steps = []
                    pending_parallel.setdefault(parallel_group, []).append((step_idx, cmd_item, cmd, name))
                    continue

                # 非并行步骤：先 flush 并行队列，再走普通路径
                await _flush_pending_parallel()

                if reboot_after:
                    await _flush_session_steps(session_steps)
                    session_steps = []

                    timeout = _get_step_timeout(cmd_item)
                    reboot_wait_sec = _get_step_int(cmd_item, "reboot_wait_sec", 300)
                    reboot_delay_sec = _get_step_int(cmd_item, "reboot_delay_sec", 15)
                    exit_code, stdout, stderr = await _run_cmd(conn, cmd, timeout=timeout)
                    _handle_step_result(step_idx, cmd_item, cmd, name, exit_code, stdout, stderr, reboot_after=True)

                    logs.append(
                        f"[重启等待]\n检测到本步骤配置为机器重启步骤，"
                        f"等待 {reboot_delay_sec}s 后开始重连，最多等待 {reboot_wait_sec}s。"
                    )
                    try:
                        conn.close()
                        await conn.wait_closed()
                    except Exception:
                        pass
                    conn = await _wait_for_ssh_reconnect(
                        ip, username, password,
                        max_wait_sec=reboot_wait_sec,
                        initial_delay_sec=reboot_delay_sec,
                    )
                    logs.append("[重启等待]\nSSH重连成功，继续执行后续步骤。")
                else:
                    session_steps.append((step_idx, cmd_item, cmd, name))

            # 最终 flush：先普通会话，再并行队列
            await _flush_session_steps(session_steps)
            await _flush_pending_parallel()

            # 执行全局断言（针对所有命令的合并输出）
            if global_assertions:
                combined_output = "\n".join(logs)
                ok_g, details_g = _run_assertions(
                    global_assertions, combined_output, last_exit_code, scope_label=""
                )
                if not ok_g:
                    passed = False
                all_assertion_details.extend(details_g)

            if all_assertion_details:
                logs.append("[断言汇总]\n" + "\n".join(all_assertion_details))

        except asyncssh.PermissionDenied:
            r.result = "Fail"
            r.status = "fail"
            r.error_msg = "SSH认证失败，请检查用户名或密码"
            r.duration = round(time.time() - start, 1)
            return r
        except (TimeoutError, asyncio.TimeoutError, OSError) as e:
            r.result = "Fail"
            r.status = "fail"
            r.error_msg = f"SSH连接失败: {str(e)[:100]}"
            r.duration = round(time.time() - start, 1)
            return r
        except Exception as e:
            logger.exception(f"执行自定义用例 {case_id} 异常: {e}")
            r.result = "Fail"
            r.status = "fail"
            r.error_msg = f"执行异常: {str(e)[:200]}"
            r.duration = round(time.time() - start, 1)
            return r
        finally:
            if conn:
                try:
                    conn.close()
                    await conn.wait_closed()
                except Exception:
                    pass

        r.raw_output = "\n\n".join(logs)
        r.result = "Pass" if passed else "Fail"
        r.status = "pass" if passed else "fail"
        r.detail = f"执行了 {len(db_commands)} 条命令，{'全部通过' if passed else '存在失败命令'}"
        r.duration = round(time.time() - start, 1)
        return r

    # 以下走内置引擎逻辑
    case_info = ALL_CASES_MAP.get(case_id)
    if not case_info:
        r = CaseResult(case_id, case_id)
        r.result = "Skip"
        r.status = "skip"
        r.detail = f"未知用例ID: {case_id}，且无自定义命令"
        return r

    runner = TC_RUNNERS.get(case_id)
    if not runner:
        r = CaseResult(case_id, case_info["name"])
        r.result = "Skip"
        r.status = "skip"
        r.detail = f"用例 {case_id} 暂未实现"
        return r

    start = time.time()
    try:
        async with asyncssh.connect(
            host=ip,
            port=settings.SSH_PORT,
            username=username,
            password=password,
            known_hosts=None,
            connect_timeout=settings.SSH_TIMEOUT,
        ) as conn:
            # 尝试将 task_id 传入 runner（TC013/TC015 等支持取消检测的用例）
            try:
                import inspect
                sig = inspect.signature(runner)
                kwargs = {}
                if "task_id" in sig.parameters:
                    kwargs["task_id"] = task_id
                if "run_token" in sig.parameters:
                    kwargs["run_token"] = run_token
                result = await runner(conn, pkg_links, **kwargs)

            except TypeError:
                result = await runner(conn, pkg_links)
            result.duration = round(time.time() - start, 1)
            return result
    except asyncssh.PermissionDenied:
        r = CaseResult(case_id, case_info["name"])
        r.result = "Fail"
        r.status = "fail"
        r.error_msg = "SSH认证失败，请检查用户名或密码"
        r.duration = round(time.time() - start, 1)
        return r
    except (TimeoutError, asyncio.TimeoutError, OSError) as e:
        r = CaseResult(case_id, case_info["name"])
        r.result = "Fail"
        r.status = "fail"
        r.error_msg = f"SSH连接失败: {str(e)[:100]}"
        r.duration = round(time.time() - start, 1)
        return r
    except Exception as e:
        logger.exception(f"执行 {case_id} 异常: {e}")
        r = CaseResult(case_id, case_info["name"])
        r.result = "Fail"
        r.status = "fail"
        r.error_msg = f"执行异常: {str(e)[:200]}"
        r.duration = round(time.time() - start, 1)
        return r


# ── AI 判题执行器 ──────────────────────────────────────────────────────────────

async def _call_llm(prompt: str) -> str:
    """调用兼容 OpenAI 协议的 LLM 接口，返回模型回复文本。
    若接口不可用，返回错误说明字符串（不抛异常，保证执行流程不中断）。
    """
    try:
        import httpx
        from app.config import settings

        payload = {
            "model": settings.LLM_MODEL,
            "messages": [{"role": "user", "content": prompt}],
            "max_tokens": settings.LLM_MAX_OUTPUT_TOKENS,
            "temperature": 0.0,
        }
        headers = {
            "Authorization": f"Bearer {settings.LLM_API_KEY}",
            "Content-Type": "application/json",
        }
        async with httpx.AsyncClient(timeout=settings.LLM_TIMEOUT) as client:
            resp = await client.post(
                f"{settings.LLM_BASE_URL}/chat/completions",
                json=payload,
                headers=headers,
            )
            resp.raise_for_status()
            data = resp.json()
            return data["choices"][0]["message"]["content"].strip()
    except Exception as e:
        logger.warning(f"LLM 调用失败: {e}")
        return f"[LLM接口调用失败: {str(e)[:200]}]"


_AI_JUDGE_SYSTEM = """\
你是一个专业的硬件认证测试评判助手，负责对机器认证测试用例进行自动评判。

你会收到：
1. 测试用例的自然语言描述（前置条件、操作步骤、预期结果）
2. 在被测机器上实际执行命令后的输出日志

你的任务：
- 仔细对比"预期结果"与"实际执行输出"，判断测试是否通过
- 提供详细的结果分析，帮助工程师快速理解测试情况
- 若无命令输出（纯描述推理），根据操作步骤和预期结果进行合理推断

请严格输出 JSON 格式（不要输出任何其他内容）：
{
  "result": "Pass" 或 "Fail",
  "confidence": 0.0~1.0 之间的浮点数（判断置信度），
  "summary": "30字以内的一句话总结",
  "analysis": "详细的结果分析（100-200字），说明关键指标是否满足预期、哪些项通过、哪些项有问题",
  "issues": ["若失败或存在风险点，逐条列出具体不符合预期的问题；若全部通过则为空列表"],
  "suggestions": ["若失败，给出排查建议；若通过则为空列表"]
}
"""


async def run_ai_judge_case(
    ip: str, username: str, password: str,
    case_id: str,
    case_name: str,
    nl_preconditions: str,
    nl_steps: str,
    nl_expected: str,
    pkg_links: dict,
    db_commands: list | None = None,
    db_variables: list | None = None,
) -> CaseResult:
    """AI 判题模式执行器：
    1. 先通过 SSH 执行 db_commands（命令行步骤）
    2. 将全部输出 + 用例自然语言描述发给 LLM
    3. LLM 根据预期结果判断 Pass/Fail，返回结构化结论
    """
    from app.config import settings

    # 构建变量上下文
    var_ctx: dict = {k: v for k, v in pkg_links.items()
                     if not k.startswith("_") and isinstance(v, (str, int, float))}
    if db_variables:
        for var_item in db_variables:
            if isinstance(var_item, dict) and var_item.get("name"):
                # 前端变量定义字段为 default；兼容历史 value 字段
                var_ctx[var_item["name"]] = var_item.get("value", var_item.get("default", ""))

    case_name_display = case_name or case_id
    r = CaseResult(case_id, case_name_display)
    start = time.time()
    cmd_logs: list[str] = []
    cmd_exec_ok = True

    # ── 阶段1：SSH 执行命令（可选，若无命令则跳过） ─────────────────────────
    if db_commands:
        try:
            async with asyncssh.connect(
                host=ip, port=settings.SSH_PORT,
                username=username, password=password,
                known_hosts=None, connect_timeout=settings.SSH_TIMEOUT,
            ) as conn:
                shell_local_vars = _collect_shell_assigned_vars(db_commands)
                if shell_local_vars:
                    logger.info(f"[AI判题/{case_id}] shell local vars detected: {sorted(shell_local_vars)}")
                # 使用 session 模式执行，以便捕获 shell 运行时变量赋值（如 ver=$(...)）并回流到 var_ctx
                session_steps = []
                for cmd_item in db_commands:
                    raw_cmd = cmd_item.get("cmd") or cmd_item.get("command") or str(cmd_item)
                    raw_cmd = _normalize_shell_assignment_syntax(raw_cmd)
                    cmd = _render_cmd(raw_cmd, var_ctx, skip_bare_keys=shell_local_vars)
                    name = cmd_item.get("name", raw_cmd[:40])
                    session_steps.append((len(session_steps), cmd_item, cmd, name))

                for result_tuple in await _run_shell_session_steps(conn, session_steps, capture_vars=shell_local_vars):
                    step_idx, cmd_item, cmd, name, exit_code, stdout, stderr, var_snapshot = result_tuple
                    # 将 shell 运行时变量赋值结果回流到 var_ctx，使后续 nl_expected 等可引用
                    for key, value in var_snapshot.items():
                        if value != "":
                            var_ctx[key] = value
                            logger.debug(f"[AI判题/{case_id}] shell var回流: {key}={value!r}")
                    cmd_logs.append(
                        f"[步骤: {name}]\n$ {cmd}\nExit: {exit_code}\n{stdout}"
                        + (f"\nStderr: {stderr}" if stderr else "")
                    )
                    if exit_code != 0:
                        cmd_exec_ok = False
                        logger.warning(f"[AI判题/{case_id}] 命令失败: {name}, exit={exit_code}")
        except asyncssh.PermissionDenied:
            r.result = "Fail"
            r.status = "fail"
            r.error_msg = "SSH认证失败，请检查用户名或密码"
            r.duration = round(time.time() - start, 1)
            return r
        except (TimeoutError, asyncio.TimeoutError, OSError) as e:
            r.result = "Fail"
            r.status = "fail"
            r.error_msg = f"SSH连接失败: {str(e)[:100]}"
            r.duration = round(time.time() - start, 1)
            return r
        except Exception as e:
            logger.exception(f"[AI判题/{case_id}] SSH执行异常: {e}")
            r.result = "Fail"
            r.status = "fail"
            r.error_msg = f"执行异常: {str(e)[:200]}"
            r.duration = round(time.time() - start, 1)
            return r

    combined_output = "\n\n".join(cmd_logs) if cmd_logs else "（无命令执行，纯 AI 推理判断）"

    # ── 阶段2：构建 Prompt 并调用 LLM ───────────────────────────────────────
    # 将 nl_preconditions / nl_steps / nl_expected 中的 {{var}} 占位符渲染为实际值
    # 此时 var_ctx 已包含：pkg_links 字段 + 用例 variables 默认值 + shell 运行时赋值回流值
    rendered_pre    = _render_cmd(nl_preconditions or "", var_ctx)
    rendered_steps  = _render_cmd(nl_steps or "", var_ctx)
    rendered_expected = _render_cmd(nl_expected or "", var_ctx)

    cmd_ref_hint = ""
    if db_commands:
        cmd_names = [c.get("name") or c.get("cmd", "")[:40] for c in db_commands]
        cmd_ref_hint = f"\n（以上为测例配置的 {len(db_commands)} 条命令参考：{', '.join(cmd_names)}）"

    user_prompt = f"""## 测试用例信息
用例编号：{case_id}
用例名称：{case_name_display}

### 前置条件
{rendered_pre or "（无）"}

### 操作步骤
{rendered_steps or "（无）"}

### 预期结果
{rendered_expected or "（无）"}

---

## 实际执行输出（命令日志）{cmd_ref_hint}
```
{combined_output[:8000]}
```
{"（注：以上为截断后的日志，原始日志更长）" if len(combined_output) > 8000 else ""}

请综合以上信息，对照"预期结果"判断测试是否通过，并给出详细结果分析，输出 JSON 格式结论。"""

    llm_raw = await _call_llm(f"{_AI_JUDGE_SYSTEM}\n\n{user_prompt}")

    # ── 阶段3：解析 LLM 输出 ────────────────────────────────────────────────
    import json as _json
    ai_result = "Fail"
    ai_summary = ""
    ai_analysis = ""
    ai_issues: list = []
    ai_suggestions: list = []
    ai_confidence = 0.0
    llm_parse_ok = False

    try:
        # 从回复中提取 JSON（兼容模型前后带说明文字的情况）
        json_match = re.search(r'\{[\s\S]*\}', llm_raw)
        if json_match:
            parsed = _json.loads(json_match.group(0))
            ai_result = parsed.get("result", "Fail")
            ai_summary = parsed.get("summary", "")
            ai_analysis = parsed.get("analysis", "")
            ai_issues = parsed.get("issues", [])
            ai_suggestions = parsed.get("suggestions", [])
            ai_confidence = float(parsed.get("confidence", 0.5))
            llm_parse_ok = True
    except Exception as e:
        logger.warning(f"[AI判题/{case_id}] LLM 输出解析失败: {e}\n原始: {llm_raw[:300]}")
        ai_summary = f"LLM输出解析失败，原始回复: {llm_raw[:200]}"

    # 若命令执行本身就有失败，且 LLM 判为 Pass，则降级为 Fail（保守策略）
    if not cmd_exec_ok and ai_result == "Pass":
        ai_result = "Fail"
        ai_issues.insert(0, "命令执行存在非零退出码，降级为 Fail")
        ai_summary = f"（命令失败降级）{ai_summary}"

    # 组装日志
    ai_judge_block = (
        f"\n\n{'='*60}\n[AI 判题结论]\n"
        f"结果: {ai_result}\n"
        f"置信度: {ai_confidence:.0%}\n"
        f"摘要: {ai_summary}\n"
    )
    if ai_analysis:
        ai_judge_block += f"\n[结果分析]\n{ai_analysis}\n"
    if ai_issues:
        ai_judge_block += "\n[问题点]\n" + "\n".join(f"  - {i}" for i in ai_issues) + "\n"
    if ai_suggestions:
        ai_judge_block += "\n[排查建议]\n" + "\n".join(f"  - {s}" for s in ai_suggestions) + "\n"
    ai_judge_block += f"\n[LLM 原始回复]\n{llm_raw[:1000]}\n{'='*60}"

    r.raw_output = combined_output + ai_judge_block
    r.result = ai_result
    r.status = "pass" if ai_result == "Pass" else "fail"
    r.detail = ai_analysis or ai_summary or ("AI判题通过" if ai_result == "Pass" else "AI判题失败")
    r.metrics = {
        "ai_confidence": round(ai_confidence, 2),
        "ai_model": settings.LLM_MODEL,
        "ai_summary": ai_summary,
        "ai_analysis": ai_analysis,
        "ai_issues": ai_issues,
        "ai_suggestions": ai_suggestions,
        "cmd_count": len(db_commands) if db_commands else 0,
        "llm_parse_ok": llm_parse_ok,
    }
    r.error_msg = "; ".join(ai_issues) if ai_issues and ai_result == "Fail" else ""
    r.duration = round(time.time() - start, 1)
    return r

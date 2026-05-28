"""
SSH 指标采集模块
支持 Linux (Ubuntu/Kylin/OpenEuler/UOS/Bianbu/Android)、Windows (PowerShell)
"""
import asyncio
import logging
import re
from dataclasses import dataclass, field
from typing import Optional

import asyncssh

from app.config import settings

logger = logging.getLogger(__name__)


@dataclass
class CollectResult:
    success: bool = False
    error: str = ""
    status: str = "offline"

    os_type: Optional[str] = None
    os_version: Optional[str] = None
    cpu_model: Optional[str] = None
    cpu_arch: Optional[str] = None
    cpu_cores: Optional[int] = None
    cpu_usage: Optional[float] = None
    mem_total: Optional[str] = None
    mem_used: Optional[str] = None
    mem_usage: Optional[float] = None
    disk_total: Optional[str] = None
    disk_used: Optional[str] = None
    disk_usage: Optional[float] = None
    gpu_model: Optional[str] = None
    gpu_count: Optional[int] = None
    gpu_util: Optional[float] = None
    gpu_mem_usage: Optional[str] = None
    gpu_temperature: Optional[float] = None
    cpu_temperature: Optional[float] = None
    uptime: Optional[str] = None
    kernel_version: Optional[str] = None
    hmsw_version: Optional[str] = None     # 后摩 SDK/驱动版本
    daodao_version: Optional[str] = None   # 大道版本（hm_smi -a Driver_Version）
    firmware_version: Optional[str] = None # 固件版本（hm_smi -a Firmware_Version）
    lanyue_version: Optional[str] = None   # 揽月版本（待确认命令后填入）


# ──────────────────────────────────────────────────────────────────────────────
# Linux 采集命令
# ──────────────────────────────────────────────────────────────────────────────
LINUX_COMMANDS = {
    "os_info":      "cat /etc/os-release 2>/dev/null || cat /etc/issue 2>/dev/null | head -1",
    "kernel":       "uname -r",
    # 兼容中英文 lscpu（Model name / 型号名称），再回退 /proc/cpuinfo
    "cpu_model":    (
        "lscpu 2>/dev/null | grep -E '^Model name' | head -1 | sed 's/.*://;s/^ *//' | grep -v '^$' || "
        "lscpu 2>/dev/null | grep -E '^型号名称' | head -1 | sed 's/.*：//;s/.*://;s/^ *//' | grep -v '^$' || "
        "cat /proc/cpuinfo 2>/dev/null | grep 'model name' | head -1 | sed 's/.*://;s/^ *//' || "
        "lscpu 2>/dev/null | grep -E '^(CPU|Архитектура)' | head -1 | sed 's/.*://;s/^ *//'"
    ),
    "cpu_cores":    "nproc 2>/dev/null || grep -c processor /proc/cpuinfo",
    "cpu_arch":     "uname -m 2>/dev/null",
    "cpu_usage":    "top -bn1 2>/dev/null | grep 'Cpu(s)' | awk '{print $2}' | tr -d '%us,'",
    "cpu_usage_alt":"cat /proc/stat | head -1",
    "mem":          "LANG=C free -m 2>/dev/null",
    "disk":         "LANG=C df -h / 2>/dev/null | tail -1",
    "uptime":       "uptime -p 2>/dev/null || uptime",
    "cpu_temp": (
        # 先采集 thermal_zone，再采集 hwmon，合并后取最大值
        # 兼容 x86/ARM/龙芯(hwmon)/RISC-V 等不同路径
        "{ "
        "for f in /sys/class/thermal/thermal_zone*/temp; do [ -r \"$f\" ] && cat \"$f\" 2>/dev/null; done; "
        "for f in /sys/class/hwmon/hwmon*/temp*_input; do [ -r \"$f\" ] && cat \"$f\" 2>/dev/null; done; "
        "} 2>/dev/null | grep -E '^[0-9]+$' | sort -n | tail -1"
    ),
    # 后摩智能 AI 卡：自动探测多种路径，优先使用 hm_sim -a / hm_smi -a 获取完整信息
    # hm_sim 和 hm_smi 均尝试（不同版本驱动命令名不同）
    "hm_smi": (
        "HM=; "
        "for p in "
        "  hm_sim "
        "  hm_smi "
        "  hmr-smi "
        "  hx-smi "
        f" {settings.HMR_SMI_PATH} "
        "  $(find /usr/local /usr/bin /usr/sbin -name 'hm_sim' -o -name 'hm_smi' 2>/dev/null | head -1) "
        "; do "
        "  if command -v \"$p\" >/dev/null 2>&1 || [ -x \"$p\" ]; then HM=$p; break; fi; "
        "done; "
        "if [ -n \"$HM\" ]; then $HM -a 2>/dev/null || $HM 2>/dev/null; else echo 'NO_HMR'; fi"
    ),
    # NVIDIA（备用）
    "nvidia_smi":   "nvidia-smi --query-gpu=name,utilization.gpu,memory.used,memory.total,temperature.gpu --format=csv,noheader,nounits 2>/dev/null || echo 'NO_NVIDIA'",
    # 后摩驱动 SDK 版本（hm_sim 和 hm_smi 均尝试）
    "hmsw_version": (
        "( find /usr/local /usr/bin /usr/sbin -name 'hm_sim' -o -name 'hm_smi' 2>/dev/null | head -1 ) | "
        "xargs -I{} sh -c '{} -a 2>/dev/null | grep -E \"HMSW_Version|Firmware_Version\" | head -2' || echo ''"
    ),
}

# Windows PowerShell 采集命令
WIN_COMMANDS = {
    "os_info":   "(Get-WmiObject Win32_OperatingSystem).Caption",
    "os_version":"(Get-WmiObject Win32_OperatingSystem).Version",
    "cpu_model": "(Get-WmiObject Win32_Processor | Select-Object -First 1).Name",
    "cpu_cores": "(Get-WmiObject Win32_ComputerSystem).NumberOfLogicalProcessors",
    "cpu_arch":  "(Get-WmiObject Win32_Processor | Select-Object -First 1).Architecture",
    "cpu_usage": "(Get-WmiObject Win32_Processor | Measure-Object -Property LoadPercentage -Average).Average",
    "mem":       "$os=(Get-WmiObject Win32_OperatingSystem); [math]::Round($os.TotalVisibleMemorySize/1024); [math]::Round(($os.TotalVisibleMemorySize - $os.FreePhysicalMemory)/1024)",
    "disk":      "Get-PSDrive C | Select-Object Used,Free | ForEach-Object { $used=[math]::Round($_.Used/1GB,2); $free=[math]::Round($_.Free/1GB,2); \"$used $free\" }",
    "uptime":    "(Get-Date) - (gcim Win32_OperatingSystem).LastBootUpTime | ForEach-Object { \"{0}天{1}小时{2}分\" -f $_.Days,$_.Hours,$_.Minutes }",
    "kernel":    "(Get-WmiObject Win32_OperatingSystem).BuildNumber",
}


async def _run_command(conn: asyncssh.SSHClientConnection, cmd: str, timeout: int = 8) -> str:
    try:
        result = await asyncio.wait_for(conn.run(cmd), timeout=timeout)
        return (result.stdout or "").strip()
    except asyncio.TimeoutError:
        return ""
    except Exception:
        return ""


def _parse_linux_cpu_usage(stat_line: str) -> Optional[float]:
    """从 /proc/stat 计算CPU使用率（单次读取，近似值）"""
    try:
        parts = stat_line.split()
        if parts[0] != "cpu":
            return None
        vals = list(map(int, parts[1:8]))
        idle = vals[3]
        total = sum(vals)
        used = total - idle
        return round(used / total * 100, 1) if total > 0 else 0.0
    except Exception:
        return None


def _parse_mem(free_output: str):
    """解析 free -m 输出（兼容英文 Mem: 和中文 内存：）"""
    try:
        for line in free_output.splitlines():
            # 同时匹配英文 "Mem:" 和中文 "内存："
            stripped = line.strip()
            if stripped.startswith("Mem:") or stripped.startswith("内存：") or stripped.startswith("内存:"):
                parts = stripped.split()
                # 中文时第一个 token 是 "内存：" 本身，数值从 index 1 开始
                # 英文时第一个 token 是 "Mem:"，数值从 index 1 开始
                total_mb = int(parts[1])
                used_mb = int(parts[2])
                pct = round(used_mb / total_mb * 100, 1) if total_mb else 0
                total_str = f"{round(total_mb/1024, 1)} GB" if total_mb >= 1024 else f"{total_mb} MB"
                used_str = f"{round(used_mb/1024, 1)} GB" if used_mb >= 1024 else f"{used_mb} MB"
                return total_str, used_str, pct
    except Exception:
        pass
    return None, None, None


def _parse_hm_smi_v2(output: str):
    """
    解析 hm_smi -a 输出（后摩智能新格式）
    提取：型号、设备数、平均利用率、总DDR内存、温度、HMSW版本、驱动版本、固件版本
    """
    if not output or "NO_HMR" in output:
        return None, None, None, None, None, None, None, None

    model = None
    device_count = 0
    total_util = 0.0
    util_count = 0
    total_ddr_free_mb = 0.0
    total_ddr_total_mb = 0.0
    temperatures = []
    hmsw_ver = None
    drv_ver = None
    firmware_ver = None

    for line in output.splitlines():
        s = line.strip()
        # 设备数量（统计 deviceN detail infos 块）
        if "detail infos" in s.lower():
            device_count += 1
        # 型号
        if s.startswith("Model"):
            m = re.search(r':\s*(.+)', s)
            if m and not model:
                model = m.group(1).strip()
        # 利用率（IPU_Load 或 Average_Util）
        if "IPU_Load" in s or "Average_Util" in s:
            m = re.search(r'(\d+\.?\d*)\s*%', s)
            if m:
                total_util += float(m.group(1))
                util_count += 1
        # DDR 内存（每块卡的 DDR_Memory_Total / DDR_Memory_Free）
        if "DDR_Memory_Total" in s:
            m = re.search(r'(\d+\.?\d*)\s*MB', s)
            if m:
                total_ddr_total_mb += float(m.group(1))
        if "DDR_Memory_Free" in s:
            m = re.search(r'(\d+\.?\d*)\s*MB', s)
            if m:
                total_ddr_free_mb += float(m.group(1))
        # 温度（Core0/Core1 温度，取平均）
        if re.search(r'Core\d\s*:', s):
            m = re.search(r'(\d+\.?\d*)\s*C', s)
            if m:
                temperatures.append(float(m.group(1)))
        # SDK版本
        if "HMSW_Version" in s:
            m = re.search(r':\s*(.+)', s)
            if m and not hmsw_ver:
                hmsw_ver = m.group(1).strip()
        if "Driver_Version" in s:
            m = re.search(r':\s*(.+)', s)
            if m and not drv_ver:
                drv_ver = m.group(1).strip()
        # 固件版本
        if "Firmware_Version" in s:
            m = re.search(r':\s*(.+)', s)
            if m and not firmware_ver:
                firmware_ver = m.group(1).strip()

    if device_count == 0:
        return None, None, None, None, None, None, None, None

    avg_util = round(total_util / util_count, 1) if util_count > 0 else 0.0
    avg_temp = round(sum(temperatures) / len(temperatures), 1) if temperatures else None

    # 内存字符串：已用/总量 MB
    used_mb = round(total_ddr_total_mb - total_ddr_free_mb, 0)
    mem_str = f"{int(used_mb)}/{int(total_ddr_total_mb)} MB" if total_ddr_total_mb > 0 else None

    return model, device_count, avg_util, mem_str, avg_temp, hmsw_ver, drv_ver, firmware_ver


def _parse_disk(df_output: str):
    """解析 df -h 输出"""
    try:
        parts = df_output.split()
        if len(parts) >= 5:
            total = parts[1]
            used = parts[2]
            pct_str = parts[4].replace("%", "")
            pct = float(pct_str)
            return total, used, pct
    except Exception:
        pass
    return None, None, None


def _parse_hmr_smi(output: str):
    """
    解析 hmr-smi / hx-smi 输出，兼容多种格式：
    - 简单 key: value 行格式
    - CSV 格式
    """
    if not output or output.strip() == "NO_HMR":
        return None, None, None, None, None, None

    result_model = None
    result_count = 0
    result_util = None
    result_mem_used = None
    result_mem_total = None
    result_temp = None

    lines = output.splitlines()
    for line in lines:
        line_lower = line.lower()
        # 型号
        if re.search(r'(product|model|device|card)\s*[:\|]', line_lower):
            m = re.search(r'[:\|]\s*(.+)', line)
            if m:
                result_model = m.group(1).strip()
        # 数量
        if re.search(r'count|num.*card|card.*num', line_lower):
            m = re.search(r'(\d+)', line)
            if m:
                result_count = int(m.group(1))
        # 利用率
        if re.search(r'util|busy|compute', line_lower):
            m = re.search(r'(\d+\.?\d*)\s*%', line)
            if m:
                result_util = float(m.group(1))
        # 显存
        if re.search(r'mem|memory|vram', line_lower):
            m = re.search(r'(\d+)\s*/\s*(\d+)', line)
            if m:
                result_mem_used = int(m.group(1))
                result_mem_total = int(m.group(2))
        # 温度
        if re.search(r'temp', line_lower):
            m = re.search(r'(\d+\.?\d*)\s*[°℃C]?', line)
            if m:
                result_temp = float(m.group(1))

    mem_str = None
    if result_mem_used is not None and result_mem_total is not None:
        mem_str = f"{result_mem_used}/{result_mem_total} MB"

    return result_model, result_count or None, result_util, mem_str, result_temp, None


def _parse_nvidia_smi(output: str):
    """解析 nvidia-smi CSV 输出"""
    if not output or "NO_NVIDIA" in output:
        return None, None, None, None, None
    lines = [l.strip() for l in output.splitlines() if l.strip()]
    if not lines:
        return None, None, None, None, None
    try:
        parts = lines[0].split(",")
        model = parts[0].strip() if len(parts) > 0 else None
        util = float(parts[1].strip()) if len(parts) > 1 else None
        mem_used = int(parts[2].strip()) if len(parts) > 2 else None
        mem_total = int(parts[3].strip()) if len(parts) > 3 else None
        temp = float(parts[4].strip()) if len(parts) > 4 else None
        mem_str = f"{mem_used}/{mem_total} MB" if mem_used and mem_total else None
        return model, len(lines), util, mem_str, temp
    except Exception:
        return None, None, None, None, None


async def collect_linux(conn: asyncssh.SSHClientConnection) -> CollectResult:
    r = CollectResult(success=True, status="online")

    # 并发执行所有命令
    tasks = {k: _run_command(conn, v) for k, v in LINUX_COMMANDS.items()}
    results = {}
    for k, coro in tasks.items():
        results[k] = await coro

    # OS信息
    os_raw = results.get("os_info", "")
    os_name, os_ver = "", ""
    for line in os_raw.splitlines():
        if line.startswith("PRETTY_NAME="):
            os_name = line.split("=", 1)[1].strip().strip('"')
            break
        if line.startswith("NAME="):
            os_name = line.split("=", 1)[1].strip().strip('"')
        if line.startswith("VERSION="):
            os_ver = line.split("=", 1)[1].strip().strip('"')
    if not os_name:
        os_name = os_raw.splitlines()[0] if os_raw else "Linux"
    r.os_type = os_name
    r.os_version = os_ver or os_name

    # 内核
    r.kernel_version = results.get("kernel", "")

    # CPU 型号：去除多余空白、中文列名前缀
    cpu_model_raw = results.get("cpu_model", "") or ""
    for _line in cpu_model_raw.splitlines():
        _line = _line.strip()
        if not _line:
            continue
        # 去除 "型号名称：" "Model name:" 等可能残留的前缀
        for prefix in ["型号名称：", "型号名称:", "Model name:", "model name:"]:
            if _line.startswith(prefix):
                _line = _line[len(prefix):].strip()
                break
        if _line:
            r.cpu_model = _line
            break
    else:
        r.cpu_model = None

    try:
        r.cpu_cores = int(results.get("cpu_cores", "0") or 0) or None
    except Exception:
        r.cpu_cores = None

    # CPU 架构（uname -m 输出规范化）
    _arch_raw = (results.get("cpu_arch", "") or "").strip().lower()
    _arch_map = {
        "x86_64": "x86_64", "amd64": "x86_64",
        "i386": "x86", "i486": "x86", "i586": "x86", "i686": "x86",
        "aarch64": "ARM64", "arm64": "ARM64",
        "armv7l": "ARM32", "armv6l": "ARM32", "arm": "ARM32",
        "loongarch64": "LoongArch64", "loongarch32": "LoongArch32",
        "riscv64": "RISC-V 64", "riscv32": "RISC-V 32",
        "mips64": "MIPS64", "mips": "MIPS",
        "sw_64": "SW-64",
    }
    r.cpu_arch = _arch_map.get(_arch_raw, _arch_raw.upper() if _arch_raw else None)

    # CPU使用率
    top_out = results.get("cpu_usage", "")
    stat_out = results.get("cpu_usage_alt", "")
    cpu_pct = None
    if top_out:
        try:
            cpu_pct = float(top_out.split()[0].replace(",", "."))
        except Exception:
            pass
    if cpu_pct is None and stat_out:
        cpu_pct = _parse_linux_cpu_usage(stat_out)
    r.cpu_usage = cpu_pct

    # 内存（兼容中英文 free 输出）
    mem_raw = results.get("mem", "")
    r.mem_total, r.mem_used, r.mem_usage = _parse_mem(mem_raw)

    # 磁盘
    disk_raw = results.get("disk", "")
    r.disk_total, r.disk_used, r.disk_usage = _parse_disk(disk_raw)

    # Uptime
    r.uptime = results.get("uptime", "") or None

    # CPU温度（毫摄氏度转摄氏度，兼容多种热区路径）
    temp_raw = results.get("cpu_temp", "").strip().splitlines()
    # 取最后一行（已排序，最大值在最后）
    for _t in reversed(temp_raw):
        _t = _t.strip()
        if re.match(r'^\d+$', _t):
            val = int(_t)
            # 毫摄氏度（>=1000）转换，否则直接用（单位已是摄氏度）
            r.cpu_temperature = round(val / 1000, 1) if val >= 1000 else float(val)
            break

    # ── AI卡：优先使用新版 hm_smi -a 格式，回退旧格式，最后 NVIDIA ──
    hm_out = results.get("hm_smi", "")
    if hm_out and "NO_HMR" not in hm_out:
        # 先尝试新版 hm_smi -a 格式（含 Model / DDR_Memory / IPU_Load 等字段）
        model, count, util, mem_str, temp, hmsw_ver, drv_ver, firmware_ver = _parse_hm_smi_v2(hm_out)
        if model:
            r.gpu_model = model
            r.gpu_count = count
            r.gpu_util = util
            r.gpu_mem_usage = mem_str
            r.gpu_temperature = temp
            r.hmsw_version = hmsw_ver or drv_ver
            r.daodao_version = drv_ver  # 大道版本 = Driver_Version
            r.firmware_version = firmware_ver  # 固件版本 = Firmware_Version
        else:
            # 回退旧格式
            model, count, util, mem_str, temp, _ = _parse_hmr_smi(hm_out)
            if model:
                r.gpu_model = model
                r.gpu_count = count
                r.gpu_util = util
                r.gpu_mem_usage = mem_str
                r.gpu_temperature = temp
    else:
        nvidia_out = results.get("nvidia_smi", "")
        model, count, util, mem_str, temp = _parse_nvidia_smi(nvidia_out)
        if model:
            r.gpu_model = model
            r.gpu_count = count
            r.gpu_util = util
            r.gpu_mem_usage = mem_str
            r.gpu_temperature = temp

    return r


async def collect_windows(conn: asyncssh.SSHClientConnection) -> CollectResult:
    r = CollectResult(success=True, status="online")

    async def ps(cmd: str) -> str:
        full_cmd = f"powershell -NoProfile -NonInteractive -Command \"{cmd}\""
        return await _run_command(conn, full_cmd)

    tasks = {k: ps(v) for k, v in WIN_COMMANDS.items()}
    results = {}
    for k, coro in tasks.items():
        results[k] = await coro

    r.os_type = "Windows"
    r.os_version = f"{results.get('os_info', 'Windows')} {results.get('os_version', '')}".strip()
    r.kernel_version = results.get("kernel", "")
    r.cpu_model = results.get("cpu_model", "") or None
    # WMI Architecture: 0=x86, 1=MIPS, 2=Alpha, 3=PowerPC, 5=ARM, 6=ia64, 9=x86_64, 12=ARM64
    _win_arch_map = {"0": "x86", "9": "x86_64", "5": "ARM32", "12": "ARM64", "6": "ia64", "1": "MIPS"}
    _arch_code = (results.get("cpu_arch", "") or "").strip()
    r.cpu_arch = _win_arch_map.get(_arch_code, f"x86_64" if not _arch_code else _arch_code)
    try:
        r.cpu_cores = int(results.get("cpu_cores", "0").strip() or 0) or None
    except Exception:
        r.cpu_cores = None
    try:
        r.cpu_usage = float(results.get("cpu_usage", "").strip() or 0) or None
    except Exception:
        r.cpu_usage = None

    # 内存 (MB)
    mem_raw = results.get("mem", "").strip().splitlines()
    try:
        if len(mem_raw) >= 2:
            total_mb = int(mem_raw[0].strip())
            used_mb = int(mem_raw[1].strip())
            pct = round(used_mb / total_mb * 100, 1) if total_mb else 0
            r.mem_total = f"{round(total_mb/1024, 1)} GB" if total_mb >= 1024 else f"{total_mb} MB"
            r.mem_used = f"{round(used_mb/1024, 1)} GB" if used_mb >= 1024 else f"{used_mb} MB"
            r.mem_usage = pct
    except Exception:
        pass

    # 磁盘
    disk_raw = results.get("disk", "").strip()
    try:
        parts = disk_raw.split()
        used_gb = float(parts[0])
        free_gb = float(parts[1])
        total_gb = round(used_gb + free_gb, 2)
        pct = round(used_gb / total_gb * 100, 1) if total_gb else 0
        r.disk_total = f"{total_gb} GB"
        r.disk_used = f"{used_gb} GB"
        r.disk_usage = pct
    except Exception:
        pass

    r.uptime = results.get("uptime", "") or None

    return r


async def detect_os(conn: asyncssh.SSHClientConnection) -> str:
    """检测远端操作系统类型"""
    out = await _run_command(conn, "uname -s 2>/dev/null || echo Windows")
    if "Windows" in out or out == "":
        # 尝试 PowerShell
        ps_out = await _run_command(conn, "powershell -NoProfile -Command \"[System.Environment]::OSVersion.Platform\" 2>/dev/null")
        if "Win" in ps_out:
            return "windows"
        return "windows"
    return "linux"


async def collect_machine(ip: str, username: str, password: str) -> CollectResult:
    """主采集入口"""
    try:
        conn_kwargs = dict(
            host=ip,
            port=settings.SSH_PORT,
            username=username,
            password=password,
            known_hosts=None,
            connect_timeout=settings.SSH_TIMEOUT,
        )
        async with asyncssh.connect(**conn_kwargs) as conn:
            os_type = await detect_os(conn)
            if os_type == "windows":
                return await collect_windows(conn)
            else:
                return await collect_linux(conn)
    except asyncssh.PermissionDenied:
        r = CollectResult()
        r.error = "认证失败，请检查用户名或密码"
        r.status = "offline"
        return r
    except asyncssh.ConnectionLost:
        r = CollectResult()
        r.error = "连接断开"
        r.status = "offline"
        return r
    except (TimeoutError, asyncio.TimeoutError):
        r = CollectResult()
        r.error = "连接超时，请检查IP地址或网络"
        r.status = "offline"
        return r
    except OSError as e:
        r = CollectResult()
        r.error = f"网络不可达：{str(e)[:100]}"
        r.status = "offline"
        return r
    except Exception as e:
        logger.exception(f"采集异常 {ip}: {e}")
        r = CollectResult()
        r.error = "采集失败，请检查网络或认证信息"
        r.status = "collecting_failed"
        return r


async def test_connection(ip: str, username: str, password: str) -> tuple[bool, str]:
    """仅测试SSH连通性"""
    try:
        async with asyncssh.connect(
            host=ip,
            port=settings.SSH_PORT,
            username=username,
            password=password,
            known_hosts=None,
            connect_timeout=settings.SSH_TIMEOUT,
        ) as conn:
            await conn.run("echo ok")
        return True, "连接成功"
    except asyncssh.PermissionDenied:
        return False, "认证失败，请检查用户名或密码"
    except (TimeoutError, asyncio.TimeoutError):
        return False, "连接超时，请检查IP地址或网络"
    except OSError as e:
        return False, f"网络不可达：{str(e)[:80]}"
    except Exception as e:
        return False, "连接失败，请检查网络或认证信息"

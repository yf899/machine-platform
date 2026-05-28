import logging
import os
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse

from fastapi.staticfiles import StaticFiles

from app.config import settings
from app.database import init_db, AsyncSessionLocal
from app.models import SystemUser
from app.scheduler import start_scheduler, stop_scheduler
from app.security import hash_password

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)

# ── 全局未捕获异常日志（防止静默崩溃）──────────────────────────────────────
import sys, threading

def _handle_unhandled_exception(exc_type, exc_value, exc_tb):
    if issubclass(exc_type, KeyboardInterrupt):
        sys.__excepthook__(exc_type, exc_value, exc_tb)
        return
    logger.critical("未捕获的异常导致进程退出", exc_info=(exc_type, exc_value, exc_tb))

def _handle_thread_exception(args):
    if args.exc_type is SystemExit:
        return
    logger.critical("线程未捕获异常 [%s]", args.thread.name, exc_info=(args.exc_type, args.exc_value, args.exc_traceback))

sys.excepthook = _handle_unhandled_exception
threading.excepthook = _handle_thread_exception


async def ensure_admin_user():
    """确保初始管理员账户存在"""
    from sqlalchemy import select
    async with AsyncSessionLocal() as db:
        result = await db.execute(
            select(SystemUser).where(SystemUser.username == settings.ADMIN_USERNAME)
        )
        user = result.scalar_one_or_none()
        if not user:
            admin = SystemUser(
                username=settings.ADMIN_USERNAME,
                password_hash=hash_password(settings.ADMIN_PASSWORD),
                is_active=True,
            )
            db.add(admin)
            await db.commit()
            logger.info(f"初始管理员账户已创建: {settings.ADMIN_USERNAME}")


async def ensure_all_testcase_data():
    """确保所有默认测例的操作步骤和预期结果完整（启动时自动初始化）"""
    import json
    from sqlalchemy import select
    from app.models import TestCase

    # ── 各测例默认数据定义 ────────────────────────────────────────────────
    # type 说明：
    #   stdout_contains   → 命令输出包含指定字符串
    #   numeric_compare   → 从输出中提取数值后与 expected 做大小比较（支持 >=、>、<=、<、==）
    #   exit_code         → 命令退出码
    DEFAULT_DATA = {
        # TC001 硬件配置验证
        "TC001": {
            "commands": [
                {"name": "采集CPU信息",  "cmd": "lscpu"},
                {"name": "采集内存信息", "cmd": "cat /proc/meminfo | grep Mem"},
                {"name": "采集存储信息", "cmd": "df -h"},
                {"name": "采集PCIe设备", "cmd": "lspci 2>/dev/null"},
            ],
            "assertions": [
                {"type": "stdout_contains", "operator": "contains",
                 "expected": "Model name", "description": "CPU型号信息可正常采集"},
                {"type": "numeric_compare", "operator": ">=",
                 "expected": "16", "unit": "GB",
                 "extract": "MemTotal",
                 "description": "内存 ≥ 16GB"},
                {"type": "numeric_compare", "operator": ">=",
                 "expected": "128", "unit": "GB",
                 "extract": "RootDisk_GB",
                 "description": "根分区存储 ≥ 128GB"},
                {"type": "stdout_contains", "operator": "contains",
                 "expected": "1f6b:0c00", "description": "PCIe AI加速卡（1f6b:0c00）存在"},
            ],
        },
        # TC001 别名（TestCase_001）
        "TestCase_001": {
            "commands": [
                {"name": "采集CPU信息",  "cmd": "lscpu"},
                {"name": "采集内存信息", "cmd": "cat /proc/meminfo | grep Mem"},
                {"name": "采集存储信息", "cmd": "df -h"},
                {"name": "采集PCIe设备", "cmd": "lspci 2>/dev/null"},
            ],
            "assertions": [
                {"type": "stdout_contains", "operator": "contains",
                 "expected": "Model name", "description": "CPU型号信息可正常采集"},
                {"type": "numeric_compare", "operator": ">=",
                 "expected": "16", "unit": "GB",
                 "extract": "MemTotal",
                 "description": "内存 ≥ 16GB"},
                {"type": "numeric_compare", "operator": ">=",
                 "expected": "128", "unit": "GB",
                 "extract": "RootDisk_GB",
                 "description": "根分区存储 ≥ 128GB"},
                {"type": "stdout_contains", "operator": "contains",
                 "expected": "1f6b:0c00", "description": "PCIe AI加速卡（1f6b:0c00）存在"},
            ],
        },
        # TC002 软件配置验证
        "TC002": {
            "commands": [
                {"name": "查询OS版本与内核", "cmd": "uname -a"},
                {"name": "查询发行版详情",   "cmd": "cat /etc/os-release | grep -E 'PRETTY_NAME|VERSION_ID'"},
            ],
            "assertions": [
                {"type": "stdout_contains", "operator": "contains",
                 "expected": "Linux", "description": "系统为Linux"},
                {"type": "numeric_compare", "operator": ">=",
                 "expected": "5.4", "unit": "",
                 "extract": "KernelVersion",
                 "description": "内核版本 ≥ 5.4"},
            ],
        },
        # TC003 芯片大道驱动安装
        "TC003": {
            "commands": [
                {"name": "创建工作目录",     "cmd": "mkdir -p $HOME/dadao/"},
                {"name": "上传/下载驱动包",  "cmd": "wget -q '<driver_url>' -O $HOME/dadao/<pkg>.run"},
                {"name": "安装驱动",         "cmd": "sudo $HOME/dadao/<pkg>.run install all"},
                {"name": "验证驱动版本",     "cmd": "hm_smi -a"},
            ],
            "assertions": [
                {"type": "stdout_contains", "operator": "contains",
                 "expected": "Driver_Version", "description": "驱动安装成功，hm_smi可读取Driver_Version"},
            ],
        },
        # TC004 固件版本升级
        "TC004": {
            "commands": [
                {"name": "解压固件包",       "cmd": "tar -xvf <firmware>.tar"},
                {"name": "烧录固件（单芯片）","cmd": "sudo -E hm_upgrade_cli burn-image -d 0 -i firmware.img"},
                {"name": "重启设备",         "cmd": "sudo -E hm_upgrade_cli reboot-device -d 0"},
                {"name": "验证固件版本",     "cmd": "hm_smi -a"},
            ],
            "assertions": [
                {"type": "stdout_contains", "operator": "contains",
                 "expected": "Firmware_Version", "description": "固件升级后可读取Firmware_Version"},
            ],
        },
        # TC005 Runtime安装
        "TC005": {
            "commands": [
                {"name": "下载Runtime包",  "cmd": "wget -q '<runtime_url>' -O $HOME/dadao/<pkg>.tar.gz"},
                {"name": "安装Runtime",    "cmd": "pip3 install $HOME/dadao/<pkg>.tar.gz"},
                {"name": "验证安装",       "cmd": "pip3 show houmo_tcim_runtime_xh2"},
            ],
            "assertions": [
                {"type": "stdout_contains", "operator": "contains",
                 "expected": "Version", "description": "pip3 show 返回 Version"},
                {"type": "stdout_contains", "operator": "contains",
                 "expected": "Location", "description": "pip3 show 返回 Location"},
            ],
        },
        # TC006 供电验证
        "TC006": {
            "commands": [
                {"name": "下载压力测试包",  "cmd": "wget -q '<power_test_url>' -O $HOME/dadao/powersupply_themal_test.zip"},
                {"name": "解压",           "cmd": "cd $HOME/dadao && unzip -o powersupply_themal_test.zip"},
                {"name": "监控功率与温度",  "cmd": "hm_smi -a -l 2"},
                {"name": "运行压力测试",    "cmd": "./warmup_perf_test -m ../warmup_model/v1.0.0/warmup_conv_1.0.0.hmm -d 1 -t 3 -l 1000"},
            ],
            "assertions": [
                {"type": "numeric_compare", "operator": "<=",
                 "expected": "30", "unit": "W",
                 "extract": "MaxPower_W",
                 "description": "最大功率 ≤ 30W"},
                {"type": "numeric_compare", "operator": "<",
                 "expected": "100", "unit": "°C",
                 "extract": "MaxTemp_C",
                 "description": "器件结温 < 100°C，未触发降频/重启"},
            ],
        },
        # TC007 散热功能验证
        "TC007": {
            "commands": [
                {"name": "监控温度与实时功率", "cmd": "hm_smi -a -l 2"},
                {"name": "运行散热压力测试",   "cmd": "./warmup_perf_test -m ../warmup_model/v1.0.0/warmup_conv_1.0.0.hmm -d 1 -t 2 -l 800"},
            ],
            "assertions": [
                {"type": "numeric_compare", "operator": "<",
                 "expected": "70", "unit": "°C",
                 "extract": "MaxTemp_C",
                 "description": "测试过程中芯片温度 < 70°C"},
            ],
        },
        # TC008 大道推理功能验证
        "TC008": {
            "commands": [
                {"name": "启动大道Docker容器", "cmd": "sudo docker run --privileged --pid=host -v /opt/:/opt2 -it harbor.houmo.ai/toolchain/release:xh2-v1.0.0-ubuntu20.04-aarch64 bash"},
                {"name": "进入示例目录",       "cmd": "cd /opt2/houmo-examples-xh2 && source env.sh"},
                {"name": "运行Qwen3推理",       "cmd": "cd /opt2/houmo-examples-xh2/apis/inferences/qwen3 && ./run.sh"},
            ],
            "assertions": [
                {"type": "stdout_contains", "operator": "contains",
                 "expected": "存算一体", "description": "返回结果中包含存算一体技术优势的响应"},
            ],
        },
        # TC009 揽月部署llama.cpp
        "TC009": {
            "commands": [
                {"name": "解压揽月框架",   "cmd": "tar zxf houmo-HLIELLama-xh2_x.y.z_linux_aarch64.tar.gz"},
                {"name": "查询支持模型",   "cmd": "./bin/model-cli query"},
                {"name": "下载模型",       "cmd": "./bin/model-cli pull $模型ID"},
                {"name": "启动推理服务",   "cmd": "export LLAMA_ENABLE_LAZY_MODE=1 && ./bin/llama-server -m ./models/<模型>.gguf --port 8081 --presence_penalty 1.5"},
            ],
            "assertions": [
                {"type": "stdout_contains", "operator": "contains",
                 "expected": "listening", "description": "服务自动监听 127.0.0.1:8081"},
            ],
        },
        # TC010 揽月部署Qwen3 VL模型
        "TC010": {
            "commands": [
                {"name": "设置环境变量",   "cmd": "export TCIM_BACKEND=Xh2HalBackend && export TCIM_RUNTIME_PATH=$(pwd) && export LD_LIBRARY_PATH=$(pwd)/lib"},
                {"name": "启动VL模型服务", "cmd": "./bin/llama-server -m models/<HiModel_xh2_qwen3-vl>.gguf --mmproj models/<mmproj>.gguf --port 8081 --presence_penalty 1.5"},
            ],
            "assertions": [
                {"type": "stdout_contains", "operator": "contains",
                 "expected": "listening", "description": "模型加载成功，服务监听端口"},
            ],
        },
        # TC011 部署Embedding模型
        "TC011": {
            "commands": [
                {"name": "启动Embedding服务", "cmd": "./bin/llama-server -m ../models/gte_Qwen2-1.5B-Q4_0.gguf --embedding --pooling last"},
            ],
            "assertions": [
                {"type": "stdout_contains", "operator": "contains",
                 "expected": "listening", "description": "Embedding模型加载成功"},
            ],
        },
        # TC012 推理性能验证
        "TC012": {
            "commands": [
                {"name": "进入示例目录并加载环境", "cmd": "cd /opt/houmo-examples-xh2 && source env.sh"},
                {"name": "编译llm_perf工具",       "cmd": "cd tools/llm_perf/ && ./build_linux.sh"},
                {"name": "执行性能测试",            "cmd": "/opt/houmo-examples-xh2/tools/bin/llm_perf --prefill prefill_model.hmm --decode decode_model.hmm --embedding quant_embedding.bin --input 128 --output 256"},
            ],
            "assertions": [
                {"type": "stdout_contains", "operator": "contains",
                 "expected": "Speed", "description": "输出包含性能指标（Speed/TTFT/TPOT/E2E TPS）"},
                {"type": "stdout_contains", "operator": "contains",
                 "expected": "TTFT", "description": "输出首Token延迟（TTFT）"},
                {"type": "stdout_contains", "operator": "contains",
                 "expected": "TPOT", "description": "输出每Token延迟（TPOT）"},
            ],
        },
        # TC013 大模型长稳测试
        "TC013": {
            "commands": [
                {"name": "启动推理服务",   "cmd": "./bin/llama-server --host 0.0.0.0 --port 8084 -m <model>.gguf"},
                {"name": "持续推理请求",   "cmd": "curl -X POST http://127.0.0.1:8084/completion -d '{\"prompt\":\"Hello\",\"n_predict\":32}'"},
                {"name": "监控芯片状态",   "cmd": "hm_smi -a"},
            ],
            "assertions": [
                {"type": "numeric_compare", "operator": "<",
                 "expected": "100", "unit": "°C",
                 "extract": "MaxTemp_C",
                 "description": "长稳测试期间最高温度 < 100°C"},
                {"type": "stdout_contains", "operator": "contains",
                 "expected": "content", "description": "推理请求均返回有效响应"},
            ],
        },
        # TC014 AI芯片驱动卸载（可选）
        "TC014": {
            "commands": [
                {"name": "卸载驱动", "cmd": "sudo ./houmo_drv_xh2_v1.0.0_linux_aarch64.run uninstall all"},
            ],
            "assertions": [
                {"type": "stdout_contains", "operator": "contains",
                 "expected": "success", "description": "命令行返回卸载成功"},
            ],
        },
        # TC015 大道推理功能验证（XH2 v1.2.0）
        "TC015": {
            "commands": [
                # 注意：SSH执行无TTY，不能使用 -it，改为 bash -c 非交互模式
                {"name": "启动大道Docker容器(v1.2.0)", "cmd": "sudo docker run --privileged --pid=host -v /opt/:/opt2 --rm harbor.houmo.ai/toolchain/release:Dadao-xh2-v1.2.0-ubuntu20.04-aarch64 bash -c \"cd /opt2/houmo-examples-xh2 && source env.sh && cd /opt2/houmo-examples-xh2/apis/inferences/qwen3 && ./run.sh\""},
            ],
            "assertions": [
                {"type": "stdout_contains", "operator": "contains",
                 "expected": "存算一体", "description": "推理返回包含存算一体技术相关内容"},
            ],
        },
    }

    async with AsyncSessionLocal() as db:
        result = await db.execute(select(TestCase))
        all_cases = result.scalars().all()

        changed = False
        for tc in all_cases:
            default = DEFAULT_DATA.get(tc.case_id)
            if not default:
                continue

            # 补全操作步骤（commands 为空时自动填入）
            existing_cmds = json.loads(tc.commands) if tc.commands else []
            if not existing_cmds:
                tc.commands = json.dumps(default["commands"], ensure_ascii=False)
                changed = True

            # 补全预期结果（assertions 为空时自动填入完整默认值）
            existing_asserts = json.loads(tc.assertions) if tc.assertions else []
            if not existing_asserts:
                tc.assertions = json.dumps(default["assertions"], ensure_ascii=False)
                changed = True
            else:
                # 已有断言：仅检查 numeric_compare 类型是否存在，不足则追加
                existing_types = {(a.get("type"), a.get("extract", "")) for a in existing_asserts}
                new_asserts = list(existing_asserts)
                for a in default["assertions"]:
                    key = (a.get("type"), a.get("extract", ""))
                    if a.get("type") == "numeric_compare" and key not in existing_types:
                        new_asserts.append(a)
                        changed = True
                if len(new_asserts) != len(existing_asserts):
                    tc.assertions = json.dumps(new_asserts, ensure_ascii=False)

        if changed:
            await db.commit()
            logger.info("所有测例操作步骤/预期结果已自动补全")


async def _load_llm_config_from_db():
    """启动时从 DB 加载 LLM 配置到 settings（持久化用户保存的配置）"""
    from sqlalchemy import select
    from app.models import SystemConfig
    _INT_KEYS = {"LLM_TIMEOUT", "LLM_MAX_OUTPUT_TOKENS"}
    async with AsyncSessionLocal() as db:
        result = await db.execute(select(SystemConfig))
        rows = result.scalars().all()
        for row in rows:
            if row.key in _INT_KEYS:
                try:
                    setattr(settings, row.key, int(row.value))
                except (ValueError, TypeError):
                    pass
            else:
                setattr(settings, row.key, row.value)
    logger.info("LLM 配置已从 DB 加载到 settings")


async def _save_running_tasks_on_shutdown():
    """后端关闭时，将正在执行的任务优雅地标记为 interrupted，
    避免重启后被孤儿清理标成 error。
    """
    from datetime import datetime
    from sqlalchemy import text
    now_iso = datetime.now().isoformat()
    try:
        async with AsyncSessionLocal() as db:
            # 将正在执行中的用例标为 interrupted
            await db.execute(text(
                "UPDATE cert_case_result SET status='interrupted', result='Interrupted', "
                "error_msg='后端重启，执行中断', finished_at=:now "
                "WHERE status = 'running'"
            ), {"now": now_iso})
            # 将未开始的 pending 用例标为 skip
            await db.execute(text(
                "UPDATE cert_case_result SET status='skipped', result='Skip', "
                "error_msg='后端重启，未能执行', finished_at=:now "
                "WHERE status = 'pending'"
            ), {"now": now_iso})
            # 汇总并关闭 running 主任务
            task_res = await db.execute(text(
                "SELECT task_id, result FROM cert_case_result "
                "WHERE task_id IN (SELECT id FROM cert_task WHERE status='running')"
            ))
            task_counts: dict[int, dict[str, int]] = {}
            for row in task_res.fetchall():
                tid, result = row
                if tid not in task_counts:
                    task_counts[tid] = {"passed": 0, "failed": 0, "skipped": 0}
                if result == "Pass":
                    task_counts[tid]["passed"] += 1
                elif result in ("Fail", "Error", "Interrupted"):
                    task_counts[tid]["failed"] += 1
                elif result in ("Skip",):
                    task_counts[tid]["skipped"] += 1
            for tid, counts in task_counts.items():
                await db.execute(text(
                    "UPDATE cert_task SET status='interrupted', finished_at=:now, "
                    "passed_cases=:passed, failed_cases=:failed, skipped_cases=:skipped, progress=100 "
                    "WHERE id=:tid AND status='running'"
                ), {"now": now_iso, "passed": counts["passed"], "failed": counts["failed"],
                    "skipped": counts["skipped"], "tid": tid})
            # 兜底：没有结果行的 running 任务
            await db.execute(text(
                "UPDATE cert_task SET status='interrupted', finished_at=:now, progress=100 "
                "WHERE status='running'"
            ), {"now": now_iso})
            await db.commit()
            logger.info("[关闭清理] 已将正在执行的任务标记为 interrupted")
    except Exception as e:
        logger.error(f"[关闭清理] 保存运行中任务失败：{e}")






@asynccontextmanager
async def lifespan(app: FastAPI):
    # 启动
    await init_db()
    await ensure_admin_user()
    await ensure_all_testcase_data()
    await _load_llm_config_from_db()
    start_scheduler()
    logger.info(f"机器管理平台启动，监听 {settings.HOST}:{settings.PORT}")
    yield
    # 关闭：优雅保存正在执行的任务，标记为 interrupted
    await _save_running_tasks_on_shutdown()
    stop_scheduler()
    logger.info("服务已停止")


app = FastAPI(
    title=settings.APP_NAME,
    version=settings.APP_VERSION,
    lifespan=lifespan,
    docs_url="/api/docs",
    redoc_url="/api/redoc",
    openapi_url="/api/openapi.json",
)

# CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# 注册路由
from app.routers import auth, machines, logs, cert, testcases, system  # noqa
app.include_router(auth.router, prefix="/api/v1")
app.include_router(machines.router, prefix="/api/v1")
app.include_router(logs.router, prefix="/api/v1")
app.include_router(cert.router, prefix="/api/v1")
app.include_router(testcases.router, prefix="/api/v1")
app.include_router(system.router, prefix="/api/v1")


# 健康检查
@app.get("/api/health")
async def health():
    return {"status": "ok", "version": settings.APP_VERSION}


# 托管前端静态文件
# 优先使用构建后的 frontend/dist，若不存在则使用内置 backend/static/index.html
frontend_dist = settings.STATIC_DIR
static_fallback = settings.STATIC_FALLBACK_DIR

if frontend_dist.exists() and frontend_dist.is_dir():
    # 使用 Vue3 构建产物
    assets_dir = frontend_dist / "assets"
    if assets_dir.exists():
        app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

    def _patched_spa_index_html() -> str:
        """兜底屏蔽旧前端产物中的“导入测例”入口（无需重打包也立即生效）。"""
        index = frontend_dist / "index.html"
        html = index.read_text(encoding="utf-8", errors="ignore")
        inject = """
<script>
(function () {
  function hideImportEntry() {
    try {
      var nodes = document.querySelectorAll('button,span,div,a');
      nodes.forEach(function (n) {
        var txt = (n.textContent || '').trim();
        if (txt === '\u5bfc\u5165\u6d4b\u4f8b') {

          var btn = n.closest('button') || n;
          if (btn && btn.style) btn.style.display = 'none';
        }
      });
    } catch (e) {}
  }
  hideImportEntry();
  setTimeout(hideImportEntry, 500);
  setTimeout(hideImportEntry, 1500);
  setInterval(hideImportEntry, 5000);
})();
</script>
"""
        if "hideImportEntry" not in html:
            html = html.replace("</body>", inject + "\n</body>")

        return html

    @app.get("/{full_path:path}")
    async def serve_spa(full_path: str):
        index = frontend_dist / "index.html"
        requested = frontend_dist / full_path
        if requested.exists() and requested.is_file():
            return FileResponse(str(requested))
        return HTMLResponse(
            content=_patched_spa_index_html(),
            headers={"Cache-Control": "no-store, no-cache, must-revalidate, max-age=0"},
        )


elif static_fallback.exists() and static_fallback.is_dir():
    # 使用内置单文件 HTML（无需构建）
    app.mount("/static", StaticFiles(directory=str(static_fallback)), name="static_files")

    @app.get("/")
    async def serve_index():
        return FileResponse(str(static_fallback / "index.html"))

    @app.get("/{full_path:path}")
    async def serve_fallback_spa(full_path: str):
        # API 路径不处理
        if full_path.startswith("api/"):
            from fastapi import HTTPException
            raise HTTPException(status_code=404)
        return FileResponse(str(static_fallback / "index.html"))
else:
    @app.get("/")
    async def root():
        return {"message": f"{settings.APP_NAME} API 服务运行中", "docs": "/api/docs"}


# 全局异常处理
@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    import traceback
    tb = traceback.format_exc()
    logger.error(f"未处理异常: {exc}\n{tb}")
    return JSONResponse(
        status_code=500,
        content={"detail": f"服务器内部错误: {exc}", "code": 500},
    )


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host=settings.HOST, port=settings.PORT, reload=False)

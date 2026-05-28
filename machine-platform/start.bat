@echo off
chcp 65001 >nul
title 机器管理平台

echo ============================================
echo   机器管理平台 - 一键启动
echo ============================================
echo.

:: ── 1. 构建前端（每次启动都重新构建，确保代码最新）──────────────────
echo [1/3] 构建前端...
cd /d "%~dp0frontend"
where node >nul 2>&1
if errorlevel 1 (
    echo [错误] 未检测到 Node.js，请先安装 Node.js 18+
    echo 下载地址: https://nodejs.org/
    pause
    exit /b 1
)
call npm install
if errorlevel 1 (
    echo [错误] npm install 失败
    pause
    exit /b 1
)
call npm run build
if errorlevel 1 (
    echo [错误] 前端构建失败
    pause
    exit /b 1
)
echo [OK] 前端构建完成

:: ── 2. 检查并创建 Python 虚拟环境 ────────────────────
cd /d "%~dp0backend"

if not exist ".venv" (
    echo [2/3] 创建 Python 虚拟环境...
    python -m venv .venv
    if errorlevel 1 (
        echo [错误] 创建虚拟环境失败，请确认 Python 3.10+ 已安装
        pause
        exit /b 1
    )
)

echo [2/3] 安装/检查 Python 依赖...
call .venv\Scripts\activate.bat
pip install -r requirements.txt -q --disable-pip-version-check
if errorlevel 1 (
    echo [错误] 依赖安装失败
    pause
    exit /b 1
)

:: ── 3. 启动服务 ────────────────────────────────────
echo [3/3] 清理旧进程并启动服务...

:: 清理占用 8000 端口的旧进程
for /f "tokens=5" %%a in ('netstat -aon 2^>nul ^| findstr ":8000 "') do (
    taskkill /F /PID %%a >nul 2>&1
)
timeout /t 2 /nobreak >nul

echo.
echo ============================================
echo   访问地址: http://localhost:8000
echo   默认账号: admin / admin123
echo   按 Ctrl+C 停止服务
echo ============================================
echo.

python main.py

pause

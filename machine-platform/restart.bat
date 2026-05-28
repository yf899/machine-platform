@echo off
chcp 65001 >nul
title 重启机器管理平台

set "NODE=C:\Users\fei.yang\.workbuddy\binaries\node\versions\20.18.0.installing.109904.__extract_temp__\node-v20.18.0-win-x64\node.exe"
set "BACKEND_DIR=%~dp0backend"
set "FRONTEND_DIR=%~dp0frontend"

:: ── 1. 构建前端 ──────────────────────────────────────────────
echo [1/2] 构建前端...
cd /d "%FRONTEND_DIR%"
if exist "%NODE%" (
    "%NODE%" node_modules\vite\bin\vite.js build
) else (
    where node >nul 2>&1
    if errorlevel 1 (
        echo [跳过] 未找到 Node.js，使用上次构建产物
    ) else (
        call npm run build
    )
)
echo [OK] 前端构建完成（或使用缓存）

:: ── 2. 清理旧的后端进程（只杀本平台 main.py）──────────────────
echo [2/2] 清理旧进程并重启后端...

:: 清理占用 8000 端口的进程
for /f "tokens=5" %%a in ('netstat -aon 2^>nul ^| findstr ":8000 "') do (
    if not "%%a"=="0" (
        echo 正在终止占用端口8000的进程 PID=%%a
        taskkill /F /PID %%a >nul 2>&1
    )
)
timeout /t 2 /nobreak >nul

:: ── 3. 启动后端 ──────────────────────────────────────────────
cd /d "%BACKEND_DIR%"
call .venv\Scripts\activate.bat

echo.
echo ============================================
echo   访问地址: http://localhost:8000
echo   默认账号: admin / admin123
echo   按 Ctrl+C 停止服务
echo ============================================
echo.

python main.py
pause

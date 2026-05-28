@echo off
chcp 65001 >nul
title 构建前端

echo ============================================
echo   构建前端静态资源
echo ============================================
echo.

cd /d "%~dp0frontend"

where node >nul 2>&1
if errorlevel 1 (
    echo [错误] 未检测到 Node.js，请先安装 Node.js 18+
    echo 下载地址: https://nodejs.org/
    pause
    exit /b 1
)

echo 安装 npm 依赖...
call npm install
if errorlevel 1 (
    echo [错误] npm install 失败
    pause
    exit /b 1
)

echo 构建前端...
call npm run build
if errorlevel 1 (
    echo [错误] 构建失败
    pause
    exit /b 1
)

echo.
echo [OK] 构建完成！产物位于 frontend/dist/
echo      运行 start.bat 启动完整服务
pause

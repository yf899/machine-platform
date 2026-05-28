@echo off
chcp 65001 >nul
title 机器管理平台 - 后端服务

cd /d "%~dp0backend"
call .venv\Scripts\activate.bat

echo ============================================
echo   机器管理平台 - 后端服务
echo   访问地址: http://localhost:8000
echo   按 Ctrl+C 停止服务
echo ============================================
echo.

python main.py

echo.
echo [服务已停止] 如需重启，请重新运行此脚本或 restart.bat
pause

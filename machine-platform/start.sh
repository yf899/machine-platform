#!/bin/bash
set -e
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BACKEND_DIR="$SCRIPT_DIR/backend"

echo "============================================"
echo "  机器管理平台 - 启动脚本"
echo "============================================"

cd "$BACKEND_DIR"

if [ ! -d ".venv" ]; then
    echo "创建虚拟环境..."
    python3 -m venv .venv
fi

source .venv/bin/activate

echo "安装/检查依赖..."
pip install -r requirements.txt -q

echo "启动服务（端口 17707）..."
python main.py

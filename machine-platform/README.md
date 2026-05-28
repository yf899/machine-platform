# 机器管理平台

基于 FastAPI + Vue3 的机器资产管理平台，支持 SSH 远程采集指标，兼容 Linux/Windows/国产操作系统及后摩智能 AI 卡。

## 功能特性

- 机器信息增删改查（分页、搜索、状态筛选）
- SSH 自动采集：CPU、内存、磁盘、AI卡（后摩智能 hmr-smi/hx-smi、NVIDIA）
- 兼容：Ubuntu、Kylin、OpenEuler、UOS、Bianbu、Windows 11
- 密码 AES-256-GCM 加密存储，前端始终显示 `******`
- JWT 认证，未登录不可访问
- 定时自动采集（默认 5 分钟）+ 手动刷新
- 操作审计日志

## 快速启动

### 环境要求

- Python 3.10+
- Node.js 18+（前端构建）

### 后端

```bash
cd machine-platform/backend

# 创建虚拟环境
python -m venv .venv
# Windows:
.venv\Scripts\activate
# Linux/Mac:
source .venv/bin/activate

# 安装依赖
pip install -r requirements.txt

# 启动（默认端口 17707）
python main.py
```

### 前端构建（可选，后端可托管静态文件）

```bash
cd machine-platform/frontend

npm install
npm run build
# 构建产物输出到 dist/，后端自动托管
```

### 开发模式（前后端分离）

```bash
# 终端1：后端
cd backend && python main.py

# 终端2：前端热更新（代理到后端 17707）
cd frontend && npm run dev
# 访问 http://localhost:5173
```

## 访问

- 生产地址：`http://<服务器IP>:17707`
- API 文档：`http://<服务器IP>:17707/api/docs`
- 默认账号：`admin` / `admin123`（请在生产环境修改）

## 环境变量配置

| 变量名 | 默认值 | 说明 |
|--------|--------|------|
| `DATABASE_URL` | SQLite（本地） | 数据库连接串，支持 MySQL：`mysql+aiomysql://user:pass@host/db` |
| `JWT_SECRET` | 默认值 | JWT 签名密钥，**生产必须修改** |
| `ENCRYPTION_KEY` | 默认值 | AES-256 密钥（base64，32字节），**生产必须修改** |
| `ADMIN_USERNAME` | `admin` | 初始管理员用户名 |
| `ADMIN_PASSWORD` | `admin123` | 初始管理员密码 |
| `SSH_TIMEOUT` | `10` | SSH 连接超时秒数 |
| `COLLECT_INTERVAL_MINUTES` | `5` | 定时采集间隔（分钟） |
| `COLLECT_MAX_WORKERS` | `10` | 并发采集最大数 |
| `HMR_SMI_PATH` | `/opt/houmox/bin/hmr-smi` | 后摩智能工具路径 |

## 使用 MySQL

```bash
pip install aiomysql
export DATABASE_URL="mysql+aiomysql://root:password@localhost:3306/machine_platform"
```

## 目录结构

```
machine-platform/
├── backend/
│   ├── main.py              # 应用入口
│   ├── requirements.txt
│   └── app/
│       ├── config.py        # 配置
│       ├── database.py      # 数据库
│       ├── models.py        # ORM 模型
│       ├── schemas.py       # Pydantic 模型
│       ├── security.py      # 加密/JWT
│       ├── auth.py          # 认证依赖
│       ├── collector.py     # SSH 采集核心
│       ├── scheduler.py     # 定时任务
│       └── routers/
│           ├── auth.py      # 登录接口
│           ├── machines.py  # 机器管理接口
│           └── logs.py      # 审计日志接口
└── frontend/
    ├── package.json
    ├── vite.config.js
    └── src/
        ├── main.js
        ├── App.vue
        ├── router/
        ├── stores/
        ├── api/
        ├── layouts/
        ├── views/
        │   ├── Login.vue
        │   ├── Machines.vue  # 机器列表
        │   └── Logs.vue      # 操作日志
        └── components/
            └── MachineDialog.vue  # 新增/编辑弹窗
```

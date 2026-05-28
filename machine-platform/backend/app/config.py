import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent

class Settings:
    APP_NAME: str = "机器管理平台"
    APP_VERSION: str = "1.0.0"

    # Server
    HOST: str = os.getenv("HOST", "0.0.0.0")
    PORT: int = int(os.getenv("PORT", "8000"))

    # Database
    DATABASE_URL: str = os.getenv(
        "DATABASE_URL",
        f"sqlite+aiosqlite:///{BASE_DIR}/machine_platform.db"
    )

    # JWT
    JWT_SECRET: str = os.getenv("JWT_SECRET", "change-this-secret-key-in-production")
    JWT_ALGORITHM: str = "HS256"
    JWT_EXPIRE_MINUTES: int = int(os.getenv("JWT_EXPIRE_MINUTES", "480"))

    # 密码加密密钥（AES-256，32字节 base64）
    ENCRYPTION_KEY: str = os.getenv(
        "ENCRYPTION_KEY",
        "bWFjaGluZS1wbGF0Zm9ybS1lbmNyeXB0aW9uLWtleQ=="
    )

    # SSH采集配置
    SSH_TIMEOUT: int = int(os.getenv("SSH_TIMEOUT", "10"))
    SSH_PORT: int = int(os.getenv("SSH_PORT", "22"))
    COLLECT_INTERVAL_MINUTES: int = int(os.getenv("COLLECT_INTERVAL_MINUTES", "5"))
    COLLECT_MAX_WORKERS: int = int(os.getenv("COLLECT_MAX_WORKERS", "10"))

    # 后摩智能工具路径
    HMR_SMI_PATH: str = os.getenv("HMR_SMI_PATH", "/opt/houmox/bin/hmr-smi")

    # 管理员账户（初始）
    ADMIN_USERNAME: str = os.getenv("ADMIN_USERNAME", "admin")
    ADMIN_PASSWORD: str = os.getenv("ADMIN_PASSWORD", "admin123")

    # AI 判题模型配置（兼容 OpenAI 协议的 LLM 接口）
    LLM_BASE_URL: str = os.getenv("LLM_BASE_URL", "http://localhost:8001/v1")
    LLM_API_KEY: str = os.getenv("LLM_API_KEY", "sk-placeholder")
    LLM_MODEL: str = os.getenv("LLM_MODEL", "qwen2.5-72b-instruct")
    LLM_TIMEOUT: int = int(os.getenv("LLM_TIMEOUT", "120"))
    LLM_MAX_OUTPUT_TOKENS: int = int(os.getenv("LLM_MAX_OUTPUT_TOKENS", "1024"))

    # CORS
    CORS_ORIGINS: list = ["*"]

    # 静态文件目录（优先级：frontend/dist > backend/static）
    STATIC_DIR: Path = BASE_DIR.parent / "frontend" / "dist"
    STATIC_FALLBACK_DIR: Path = BASE_DIR / "static"


settings = Settings()

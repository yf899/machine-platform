"""系统配置路由：读写 LLM 接口参数等系统级配置"""
from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from pydantic import BaseModel
from typing import Optional
from datetime import datetime

from app.database import get_db
from app.models import SystemConfig
from app.auth import get_current_user
from app.models import SystemUser

router = APIRouter(prefix="/system", tags=["system"])

# LLM 相关配置键列表（允许读写）
_LLM_KEYS = {
    "LLM_BASE_URL": ("LLM 接口地址（兼容 OpenAI 协议）", "http://localhost:8001/v1"),
    "LLM_API_KEY":  ("LLM API Key", "sk-placeholder"),
    "LLM_MODEL":    ("LLM 模型名称", "qwen2.5-72b-instruct"),
    "LLM_TIMEOUT":  ("LLM 接口超时秒数", "120"),
    "LLM_MAX_OUTPUT_TOKENS": ("LLM 最大输出 Token 数", "1024"),
}


class LLMConfigPatch(BaseModel):
    LLM_BASE_URL: Optional[str] = None
    LLM_API_KEY: Optional[str] = None
    LLM_MODEL: Optional[str] = None
    LLM_TIMEOUT: Optional[int] = None
    LLM_MAX_OUTPUT_TOKENS: Optional[int] = None


async def _get_cfg(db: AsyncSession, key: str) -> Optional[str]:
    row = (await db.execute(select(SystemConfig).where(SystemConfig.key == key))).scalar_one_or_none()
    return row.value if row else None


async def _set_cfg(db: AsyncSession, key: str, value: str):
    row = (await db.execute(select(SystemConfig).where(SystemConfig.key == key))).scalar_one_or_none()
    if row:
        row.value = value
        row.updated_at = datetime.utcnow()
    else:
        desc = _LLM_KEYS.get(key, ("",))[0]
        db.add(SystemConfig(key=key, value=value, description=desc))


@router.get("/config")
async def get_system_config(
    db: AsyncSession = Depends(get_db),
    _: SystemUser = Depends(get_current_user),
):
    """读取系统配置（优先从 DB 读取，fallback 到环境变量/默认值）"""
    from app.config import settings
    result = {}
    for key, (desc, default) in _LLM_KEYS.items():
        db_val = await _get_cfg(db, key)
        env_val = getattr(settings, key, None)
        result[key] = {
            "value": db_val if db_val is not None else (str(env_val) if env_val is not None else default),
            "description": desc,
            "source": "db" if db_val is not None else "default",
        }
    return result


@router.patch("/config")
async def patch_system_config(
    body: LLMConfigPatch,
    db: AsyncSession = Depends(get_db),
    current_user: SystemUser = Depends(get_current_user),
):
    """更新系统配置，同步到运行时 settings"""
    from app.config import settings

    updates = body.model_dump(exclude_none=True)
    for key, val in updates.items():
        if key in _LLM_KEYS:
            await _set_cfg(db, key, str(val))
            # 同步到运行时 settings（本进程内即时生效）
            setattr(settings, key, val if not key.endswith("TIMEOUT") and not key.endswith("TOKENS") else int(val))

    await db.commit()
    return {"message": "配置已更新", "updated": list(updates.keys())}

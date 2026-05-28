from datetime import datetime
from typing import Optional
from pydantic import BaseModel, field_validator, model_validator
import re


class MachineCreate(BaseModel):
    name: str
    ip: str
    user: str
    purpose: str
    username: str
    password: str
    daodao_version: Optional[str] = None
    lanyue_version: Optional[str] = None

    @field_validator("ip")
    @classmethod
    def validate_ip(cls, v: str) -> str:
        pattern = r"^(\d{1,3}\.){3}\d{1,3}$"
        if not re.match(pattern, v):
            raise ValueError("IP地址格式不正确")
        parts = v.split(".")
        for p in parts:
            if int(p) > 255:
                raise ValueError("IP地址格式不正确")
        return v


class MachineUpdate(BaseModel):
    name: Optional[str] = None
    ip: Optional[str] = None
    user: Optional[str] = None
    purpose: Optional[str] = None
    username: Optional[str] = None
    password: Optional[str] = None  # 空则不修改
    daodao_version: Optional[str] = None
    lanyue_version: Optional[str] = None

    @field_validator("ip")
    @classmethod
    def validate_ip(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return v
        pattern = r"^(\d{1,3}\.){3}\d{1,3}$"
        if not re.match(pattern, v):
            raise ValueError("IP地址格式不正确")
        return v


class MachineOut(BaseModel):
    id: int
    name: str
    ip: str
    user: str
    purpose: str
    username: str
    password: str = "******"  # 始终掩码

    status: Optional[str] = None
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
    hmsw_version: Optional[str] = None
    daodao_version: Optional[str] = None
    firmware_version: Optional[str] = None
    lanyue_version: Optional[str] = None
    collect_error: Optional[str] = None
    last_collect_time: Optional[datetime] = None
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None

    model_config = {"from_attributes": True}

    @model_validator(mode="after")
    def mask_password(self):
        self.password = "******"
        return self


class MachineListResponse(BaseModel):
    total: int
    page: int
    page_size: int
    items: list[MachineOut]
    online_count: int = 0
    offline_count: int = 0
    failed_count: int = 0


class RefreshResponse(BaseModel):
    success: bool
    message: str
    data: Optional[MachineOut] = None


class LoginRequest(BaseModel):
    username: str
    password: str


class LoginResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    username: str


class TestConnectRequest(BaseModel):
    ip: str
    username: str
    password: str


class TestConnectResponse(BaseModel):
    success: bool
    message: str


class AuditLogOut(BaseModel):
    id: int
    operator: str
    action: str
    target_ip: Optional[str] = None
    target_name: Optional[str] = None
    detail: Optional[str] = None
    created_at: datetime

    model_config = {"from_attributes": True}


class APIResponse(BaseModel):
    code: int = 0
    message: str = "success"
    data: Optional[object] = None

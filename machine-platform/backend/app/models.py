from datetime import datetime
from sqlalchemy import Column, Integer, String, Float, DateTime, Text, Boolean, JSON
from app.database import Base


class Machine(Base):
    __tablename__ = "machine"

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)

    # 手动字段
    name = Column(String(128), nullable=False, comment="机器名称")
    ip = Column(String(64), nullable=False, index=True, comment="机器IP")
    user = Column(String(64), nullable=False, comment="使用人")
    purpose = Column(String(256), nullable=False, comment="用途")
    username = Column(String(64), nullable=False, comment="SSH用户名")
    password_enc = Column(Text, nullable=False, comment="加密后的SSH密码")

    # 自动采集字段
    status = Column(String(32), default="unknown", comment="状态: online/offline/collecting_failed")
    os_type = Column(String(64), nullable=True, comment="操作系统类型")
    os_version = Column(String(128), nullable=True, comment="操作系统版本")
    cpu_model = Column(String(256), nullable=True, comment="CPU型号")
    cpu_arch = Column(String(64), nullable=True, comment="CPU架构，如 x86_64/aarch64/loongarch64/riscv64")
    cpu_cores = Column(Integer, nullable=True, comment="CPU核数")
    cpu_usage = Column(Float, nullable=True, comment="CPU使用率(%)")
    mem_total = Column(String(32), nullable=True, comment="总内存")
    mem_used = Column(String(32), nullable=True, comment="已用内存")
    mem_usage = Column(Float, nullable=True, comment="内存使用率(%)")
    disk_total = Column(String(32), nullable=True, comment="总磁盘")
    disk_used = Column(String(32), nullable=True, comment="已用磁盘")
    disk_usage = Column(Float, nullable=True, comment="磁盘使用率(%)")
    gpu_model = Column(String(256), nullable=True, comment="AI卡型号")
    gpu_count = Column(Integer, nullable=True, comment="AI卡数量")
    gpu_util = Column(Float, nullable=True, comment="AI卡利用率(%)")
    gpu_mem_usage = Column(String(64), nullable=True, comment="AI卡显存使用")
    gpu_temperature = Column(Float, nullable=True, comment="AI卡温度(°C)")
    cpu_temperature = Column(Float, nullable=True, comment="CPU温度(°C)")
    uptime = Column(String(128), nullable=True, comment="运行时长")
    kernel_version = Column(String(128), nullable=True, comment="内核版本")
    hmsw_version = Column(String(64), nullable=True, comment="后摩SDK/驱动版本")
    collect_error = Column(Text, nullable=True, comment="采集错误信息")
    last_collect_time = Column(DateTime, nullable=True, comment="最后采集时间")

    # 手动填写字段
    daodao_version = Column(String(64), nullable=True, comment="大道版本")
    firmware_version = Column(String(64), nullable=True, comment="固件版本（hm_smi -a Firmware_Version）")
    lanyue_version = Column(String(64), nullable=True, comment="揽月版本")

    # 记录元数据
    created_at = Column(DateTime, default=datetime.utcnow, comment="创建时间")
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, comment="更新时间")
    is_deleted = Column(Boolean, default=False, comment="软删除标记")


class AuditLog(Base):
    __tablename__ = "audit_log"

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    operator = Column(String(64), nullable=False, comment="操作人")
    action = Column(String(32), nullable=False, comment="操作类型: create/update/delete/refresh")
    target_ip = Column(String(64), nullable=True, comment="目标机器IP")
    target_name = Column(String(128), nullable=True, comment="目标机器名称")
    detail = Column(Text, nullable=True, comment="操作详情")
    created_at = Column(DateTime, default=datetime.utcnow, comment="操作时间")


class SystemUser(Base):
    __tablename__ = "system_user"

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    username = Column(String(64), unique=True, nullable=False, index=True)
    password_hash = Column(String(256), nullable=False)
    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime, default=datetime.utcnow)


class TestSuite(Base):
    """测试套：一组测例的集合，对应一次完整认证所需的所有项"""
    __tablename__ = "test_suite"

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    name = Column(String(128), nullable=False, comment="测试套名称")
    description = Column(Text, nullable=True, comment="测试套描述")
    platform_filters = Column(Text, nullable=True, comment="适用平台过滤（JSON）")
    global_variables = Column(Text, nullable=True, comment="全局变量（JSON）")
    pkg_links = Column(JSON, nullable=True, comment="软件包链接配置（JSON），如{driver_url, runtime_url, ...}")
    case_ids = Column(Text, nullable=True, comment="测例ID列表（JSON数组，含顺序）")
    is_published = Column(Boolean, default=False, comment="是否发布为认证模板")
    created_by = Column(String(64), nullable=True, comment="创建人")
    created_at = Column(DateTime, default=datetime.utcnow, comment="创建时间")
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, comment="更新时间")
    is_deleted = Column(Boolean, default=False, comment="软删除标记")


class TestCase(Base):
    """测例：最小测试单元，包含命令步骤和断言规则"""
    __tablename__ = "test_case"

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    case_id = Column(String(32), unique=True, nullable=False, index=True, comment="测例ID，如 TC001")
    name = Column(String(128), nullable=False, comment="测例名称")
    description = Column(Text, nullable=True, comment="测例描述")
    timeout_sec = Column(Integer, default=60, comment="超时时间（秒）")
    retry_count = Column(Integer, default=0, comment="失败后重试次数")
    applicable_platforms = Column(Text, nullable=True, comment="适用平台（JSON）")
    variables = Column(Text, nullable=True, comment="变量定义（JSON）")
    commands = Column(Text, nullable=True, comment="命令步骤（JSON）")
    assertions = Column(Text, nullable=True, comment="断言规则（JSON）")
    category = Column(String(32), nullable=True, comment="分类：硬件/软件/驱动/固件/功能/性能/稳定性")

    # 自然语言描述（AI 判题模式）
    exec_mode = Column(String(16), default="shell", comment="执行模式: shell（命令行）/ ai_judge（AI判题）")
    nl_preconditions = Column(Text, nullable=True, comment="前置条件（自然语言）")
    nl_steps = Column(Text, nullable=True, comment="操作步骤（自然语言）")
    nl_expected = Column(Text, nullable=True, comment="预期结果（自然语言）")

    created_by = Column(String(64), nullable=True, comment="创建人")
    created_at = Column(DateTime, default=datetime.utcnow, comment="创建时间")
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, comment="更新时间")
    deleted_at = Column(DateTime, nullable=True, comment="软删除时间（回收站）")
    is_deleted = Column(Boolean, default=False, comment="软删除标记")



class SystemConfig(Base):
    """系统配置：key-value 表，用于持久化 LLM 接口等可配置参数"""
    __tablename__ = "system_config"

    key = Column(String(64), primary_key=True, comment="配置键")
    value = Column(Text, nullable=True, comment="配置值（字符串）")
    description = Column(String(256), nullable=True, comment="配置说明")
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, comment="更新时间")


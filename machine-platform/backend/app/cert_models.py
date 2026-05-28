"""
认证平台数据模型
"""
from datetime import datetime
from sqlalchemy import Column, Integer, String, Float, DateTime, Text, Boolean, JSON
from app.database import Base


class CertTask(Base):
    """认证任务"""
    __tablename__ = "cert_task"

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    machine_id = Column(Integer, nullable=False, index=True, comment="被测机器ID")
    machine_ip = Column(String(64), nullable=False, comment="被测机器IP")
    machine_name = Column(String(128), nullable=False, comment="被测机器名称")
    machine_cpu = Column(String(128), nullable=True, comment="被测机器CPU型号")
    machine_os = Column(String(128), nullable=True, comment="被测机器操作系统")
    machine_kernel = Column(String(128), nullable=True, comment="被测机器内核版本")
    machine_gpu = Column(String(256), nullable=True, comment="被测机器AI卡型号")
    operator = Column(String(64), nullable=False, comment="操作人")

    # 关联测试套
    suite_id = Column(Integer, nullable=True, comment="来源测试套ID")
    suite_name = Column(String(128), nullable=True, comment="来源测试套名称")

    # 任务配置
    selected_cases = Column(JSON, nullable=False, comment="选中的测试用例列表，如[TC001,TC003,...]")
    pkg_links = Column(JSON, nullable=True, comment="软件包链接，如{driver_url:..., runtime_url:...}")

    # 任务状态
    status = Column(String(32), default="pending", comment="pending/running/completed/failed/cancelled")
    total_cases = Column(Integer, default=0, comment="总用例数")
    passed_cases = Column(Integer, default=0, comment="通过数")
    failed_cases = Column(Integer, default=0, comment="失败数")
    skipped_cases = Column(Integer, default=0, comment="跳过数")
    current_case = Column(String(32), nullable=True, comment="当前执行的用例")
    progress = Column(Integer, default=0, comment="进度百分比0-100")
    run_token = Column(String(64), nullable=True, index=True, comment="当前执行代号，用于防止旧协程回写")

    # 报告

    report_html = Column(Text, nullable=True, comment="HTML报告内容")
    report_path = Column(String(256), nullable=True, comment="报告文件路径")

    # 时间
    started_at = Column(DateTime, nullable=True, comment="开始时间")
    finished_at = Column(DateTime, nullable=True, comment="结束时间")
    created_at = Column(DateTime, default=datetime.utcnow, comment="创建时间")
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, comment="更新时间")
    is_deleted = Column(Boolean, default=False)


class CertCaseResult(Base):
    """单个测试用例结果"""
    __tablename__ = "cert_case_result"

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    task_id = Column(Integer, nullable=False, index=True, comment="所属任务ID")
    case_id = Column(String(16), nullable=False, comment="用例编号，如TC001")
    sort_order = Column(Integer, nullable=True, default=0, comment="在任务selected_cases中的顺序索引")
    case_name = Column(String(128), nullable=False, comment="用例名称")
    status = Column(String(16), default="pending", comment="pending/running/pass/fail/skip")
    result = Column(String(16), nullable=True, comment="Pass/Fail/Skip")
    detail = Column(Text, nullable=True, comment="详情摘要")
    raw_output = Column(Text, nullable=True, comment="原始命令输出日志（旧数据兼容，新数据存文件）")
    raw_output_path = Column(String(512), nullable=True, comment="原始日志文件路径，非空时优先读文件")
    metrics = Column(JSON, nullable=True, comment="性能指标数据，如{ttft:...,tps:...}")
    error_msg = Column(Text, nullable=True, comment="错误信息")
    started_at = Column(DateTime, nullable=True)
    finished_at = Column(DateTime, nullable=True)
    duration = Column(Float, nullable=True, comment="耗时(秒)")
    created_at = Column(DateTime, default=datetime.utcnow)

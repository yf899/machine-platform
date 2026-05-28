from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession, async_sessionmaker
from sqlalchemy.orm import DeclarativeBase
from app.config import settings

engine = create_async_engine(
    settings.DATABASE_URL,
    echo=False,
    connect_args={"check_same_thread": False} if "sqlite" in settings.DATABASE_URL else {},
)

AsyncSessionLocal = async_sessionmaker(
    engine, class_=AsyncSession, expire_on_commit=False
)


class Base(DeclarativeBase):
    pass


async def get_db():
    async with AsyncSessionLocal() as session:
        try:
            yield session
        finally:
            await session.close()


async def init_db():
    async with engine.begin() as conn:
        from app import models  # noqa
        from app import cert_models  # noqa
        await conn.run_sync(Base.metadata.create_all)
        # 兼容迁移：为旧表新增字段（若已存在则忽略）
        await _migrate_add_columns(conn)


async def _migrate_add_columns(conn):
    """为已有表新增列（SQLite 不支持 IF NOT EXISTS，需捕获异常）"""
    migrations = [
        ("cert_case_result", "raw_output_path", "VARCHAR(512)"),
        ("cert_task", "run_token", "VARCHAR(64)"),
        ("test_case", "deleted_at", "DATETIME"),
    ]


    for table, column, col_type in migrations:
        try:
            await conn.execute(
                __import__("sqlalchemy").text(
                    f"ALTER TABLE {table} ADD COLUMN {column} {col_type}"
                )
            )
        except Exception:
            pass  # 列已存在，忽略

    # 历史兼容：旧数据可能 is_deleted=1 但 deleted_at 为空，导致7天清理无法命中
    try:
        await conn.execute(
            __import__("sqlalchemy").text(
                "UPDATE test_case SET deleted_at = COALESCE(updated_at, created_at, CURRENT_TIMESTAMP) "
                "WHERE is_deleted = 1 AND deleted_at IS NULL"
            )
        )
    except Exception:
        pass


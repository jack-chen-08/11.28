"""ORM 基类与公共字段。迁移统一走 alembic（本骨架只给模型侧）。"""
import uuid
from datetime import datetime, timezone

from sqlalchemy import DateTime, String
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    pass


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=now_utc, onupdate=now_utc, nullable=False
    )


class UUIDPkMixin:
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))


class CreatedByMixin:
    """工单《统一技术约定》要求业务表统一带 created_by（操作人 ID，系统任务可为空）。"""

    created_by: Mapped[str | None] = mapped_column(String(36), nullable=True, default=None)

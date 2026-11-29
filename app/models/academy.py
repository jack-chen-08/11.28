"""ORM 模型：学院 v1 —— 训练营课期、申请表、附件、运营待办、线索。

统一字段约定（工单《统一技术约定》）：id(UUID 字符串)、org_id、site_id、
created_at、created_by、updated_at、deleted_at（软删除）；金额一律以「分」存整数。
"""
from datetime import datetime

from sqlalchemy import JSON, Boolean, DateTime, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, CreatedByMixin, TimestampMixin, UUIDPkMixin, now_utc


class SoftDeleteMixin:
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True, default=None)


class MiniUser(Base, UUIDPkMixin, TimestampMixin, CreatedByMixin):
    """小程序用户（S3-MINI 会员小程序 v1 的下游，本单以本地表 + 桩数据复现）。"""

    __tablename__ = "mini_users"

    org_id: Mapped[str] = mapped_column(String(36), nullable=False, default="org-demo")
    site_id: Mapped[str] = mapped_column(String(36), nullable=False, default="site-demo")
    openid: Mapped[str | None] = mapped_column(String(64), nullable=True)
    # 手机号为空 = 尚未完成手机号授权，提交申请前必须补齐（见 app/deps.py）
    phone: Mapped[str | None] = mapped_column(String(20), nullable=True)
    nickname: Mapped[str | None] = mapped_column(String(64), nullable=True)
    is_member: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    member_id: Mapped[str | None] = mapped_column(String(36), nullable=True)


class TrainingSession(Base, UUIDPkMixin, TimestampMixin, CreatedByMixin, SoftDeleteMixin):
    """课期：一套申请表模板 + 一个报名截止时间。"""

    __tablename__ = "academy_sessions"

    org_id: Mapped[str] = mapped_column(String(36), nullable=False, default="org-demo")
    site_id: Mapped[str] = mapped_column(String(36), nullable=False, default="site-demo")
    code: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    # 课程运营（待办接收方），真实环境为 org 内成员 ID
    operator_role: Mapped[str] = mapped_column(String(64), nullable=False, default="course_operator")
    registration_deadline: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    # {"version": 1, "questions": [...]}，模板变更只新增版本，不改历史版本
    template: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    template_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)


class Application(Base, UUIDPkMixin, TimestampMixin, CreatedByMixin, SoftDeleteMixin):
    """一份申请：同一课期同一用户只有一份，草稿可多次覆盖。"""

    __tablename__ = "academy_applications"
    __table_args__ = (UniqueConstraint("session_id", "user_id", name="uq_application_session_user"),)

    org_id: Mapped[str] = mapped_column(String(36), nullable=False, default="org-demo")
    site_id: Mapped[str] = mapped_column(String(36), nullable=False, default="site-demo")
    session_id: Mapped[str] = mapped_column(String(36), ForeignKey("academy_sessions.id"), nullable=False)
    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("mini_users.id"), nullable=False)
    # draft -> submitted -> screening -> interview -> accepted / rejected / withdrawn
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="draft")
    answers: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    attachments: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    completeness: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    withdrawn_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    template_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)


class OpsTodo(Base, UUIDPkMixin, TimestampMixin, CreatedByMixin, SoftDeleteMixin):
    """站内待办（课程运营工作台）。"""

    __tablename__ = "ops_todos"

    org_id: Mapped[str] = mapped_column(String(36), nullable=False, default="org-demo")
    site_id: Mapped[str] = mapped_column(String(36), nullable=False, default="site-demo")
    kind: Mapped[str] = mapped_column(String(64), nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    ref_type: Mapped[str] = mapped_column(String(64), nullable=False, default="academy_application")
    ref_id: Mapped[str] = mapped_column(String(36), nullable=False)
    assignee_role: Mapped[str] = mapped_column(String(64), nullable=False, default="course_operator")
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="pending")


class LeadSyncRecord(Base, UUIDPkMixin, TimestampMixin, CreatedByMixin, SoftDeleteMixin):
    """招商线索同步记录：本单只负责写入待同步/已同步记录，消费端见 app/services/lead_sync.py。"""

    __tablename__ = "lead_sync_records"

    org_id: Mapped[str] = mapped_column(String(36), nullable=False, default="org-demo")
    site_id: Mapped[str] = mapped_column(String(36), nullable=False, default="site-demo")
    application_id: Mapped[str] = mapped_column(String(36), ForeignKey("academy_applications.id"), nullable=False)
    consumer: Mapped[str] = mapped_column(String(64), nullable=False, default="lead_sync_consumer")
    payload: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="synced")
    external_ref: Mapped[str | None] = mapped_column(String(64), nullable=True)
    synced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=now_utc)

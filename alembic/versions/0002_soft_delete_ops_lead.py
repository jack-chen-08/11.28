"""ops_todos / lead_sync_records 补软删除列

《统一技术约定》要求业务表统一含 deleted_at（软删除）。0001 只给
academy_sessions / academy_applications 建了该列，本迁移补齐另外两张本单业务表；
mini_users 是 S3-MINI 桩表（真实归属 S3-MINI），随其归属工单统一处理。

Revision ID: 0002_soft_delete_ops_lead
Revises: 0001_academy_v1
Create Date: 2026-11-29
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "0002_soft_delete_ops_lead"
down_revision = "0001_academy_v1"
branch_labels = None
depends_on = None

TABLES = ("ops_todos", "lead_sync_records")


def upgrade() -> None:
    for table in TABLES:
        op.add_column(table, sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    for table in TABLES:
        op.drop_column(table, "deleted_at")

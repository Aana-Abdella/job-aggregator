"""Operational API audit trail.

Revision ID: 0003_operational_api
Revises: 0002_telegram_product
Create Date: 2026-08-13
"""

from collections.abc import Sequence

from alembic import op

from job_aggregator.infrastructure.db.models import Base

revision: str = "0003_operational_api"
down_revision: str | None = "0002_telegram_product"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    Base.metadata.tables["admin_audit_logs"].create(bind=op.get_bind(), checkfirst=True)


def downgrade() -> None:
    Base.metadata.tables["admin_audit_logs"].drop(bind=op.get_bind(), checkfirst=True)
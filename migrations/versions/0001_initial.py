"""Initial durable job aggregation schema.

Revision ID: 0001_initial
Revises:
Create Date: 2026-08-12
"""

from collections.abc import Sequence

from alembic import op

from job_aggregator.infrastructure.db.models import Base

revision: str = "0001_initial"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Keep the original revision immutable in behavior as newer product tables are
    # introduced by later revisions.
    future_tables = {
        "telegram_users",
        "user_categories",
        "user_skills",
        "saved_jobs",
        "job_alerts",
        "notification_deliveries",
    }
    Base.metadata.create_all(
        bind=op.get_bind(),
        tables=[
            table for table in Base.metadata.tables.values() if table.name not in future_tables
        ],
    )


def downgrade() -> None:
    Base.metadata.drop_all(bind=op.get_bind())

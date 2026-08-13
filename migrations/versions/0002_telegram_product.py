"""Telegram product profiles, saved jobs, alerts, and notification outbox.

Revision ID: 0002_telegram_product
Revises: 0001_initial
Create Date: 2026-08-12
"""

from collections.abc import Sequence

from alembic import op
from sqlalchemy import inspect

from job_aggregator.infrastructure.db.models import Base

revision: str = "0002_telegram_product"
down_revision: str | None = "0001_initial"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLES = (
    "telegram_users",
    "user_categories",
    "user_skills",
    "saved_jobs",
    "job_alerts",
    "notification_deliveries",
)


def upgrade() -> None:
    connection = op.get_bind()
    existing = set(inspect(connection).get_table_names())
    for name in TABLES:
        if name not in existing:
            Base.metadata.tables[name].create(bind=connection, checkfirst=True)


def downgrade() -> None:
    connection = op.get_bind()
    for name in reversed(TABLES):
        Base.metadata.tables[name].drop(bind=connection, checkfirst=True)

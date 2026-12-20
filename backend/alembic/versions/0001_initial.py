"""initial schema: documents, extractions, review_queue, approved_records (with CHECK), audit_log

Revision ID: 0001
Revises:
"""
from alembic import op
from app.db import models  # noqa: F401
from app.db.base import Base

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Baseline: created from the declarative models (includes ck_approved_requires_validation).
    # Later schema changes: `alembic revision --autogenerate -m "..."`.
    Base.metadata.create_all(bind=op.get_bind())


def downgrade() -> None:
    Base.metadata.drop_all(bind=op.get_bind())

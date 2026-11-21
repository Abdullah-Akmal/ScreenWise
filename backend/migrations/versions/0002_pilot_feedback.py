"""Add pilot feedback submissions.

Revision ID: 0002
Revises: 0001
"""

import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "pilot_feedback",
        sa.Column("id", sa.UUID(), primary_key=True, nullable=False),
        sa.Column("org_id", sa.UUID(), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("user_id", sa.UUID(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("category", sa.String(length=30), nullable=False),
        sa.Column("rating", sa.Integer(), nullable=False),
        sa.Column("message", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_pilot_feedback_org_id", "pilot_feedback", ["org_id"])
    op.create_index("ix_pilot_feedback_user_id", "pilot_feedback", ["user_id"])


def downgrade() -> None:
    op.drop_index("ix_pilot_feedback_user_id", table_name="pilot_feedback")
    op.drop_index("ix_pilot_feedback_org_id", table_name="pilot_feedback")
    op.drop_table("pilot_feedback")

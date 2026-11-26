"""Capture unanswered questions for specialist review."""

import sqlalchemy as sa
from alembic import op

revision = "0016"
down_revision = "0015"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "quality_issues",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("run_id", sa.Uuid(), nullable=False),
        sa.Column("conversation_id", sa.Uuid(), nullable=False),
        sa.Column("owner", sa.String(length=64), nullable=False),
        sa.Column("question", sa.Text(), nullable=False),
        sa.Column("reason", sa.String(length=32), nullable=False),
        sa.Column("state", sa.String(length=16), server_default="open", nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("clock_timestamp()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("run_id", name="uq_quality_issues_run"),
        sa.CheckConstraint(
            "reason IN ('insufficient_evidence', 'conflicting_sources')",
            name="ck_quality_issues_reason",
        ),
        sa.CheckConstraint(
            "state IN ('open', 'dismissed')", name="ck_quality_issues_state"
        ),
    )
    op.create_index(
        "ix_quality_issues_state_created",
        "quality_issues",
        ["state", "created_at", "id"],
    )


def downgrade() -> None:
    op.drop_index("ix_quality_issues_state_created", table_name="quality_issues")
    op.drop_table("quality_issues")

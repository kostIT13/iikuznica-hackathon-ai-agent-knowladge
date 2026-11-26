"""Add review deadlines and audited lifecycle actions for quality knowledge."""

import sqlalchemy as sa
from alembic import op

revision = "0019"
down_revision = "0018"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_constraint("uq_quality_answers_issue", "quality_verified_answers", type_="unique")
    op.add_column(
        "quality_verified_answers",
        sa.Column("revision_number", sa.Integer(), server_default="1", nullable=False),
    )
    op.create_unique_constraint(
        "uq_quality_answers_issue_revision",
        "quality_verified_answers",
        ["issue_id", "revision_number"],
    )
    op.add_column("quality_issues", sa.Column("closed_at", sa.DateTime(timezone=True)))
    op.add_column("quality_issues", sa.Column("closed_by", sa.String(length=64)))
    op.add_column("quality_issues", sa.Column("closure_reason", sa.Text()))
    op.add_column(
        "quality_verified_answers",
        sa.Column("review_due", sa.Date(), nullable=True),
    )
    op.execute(
        "UPDATE quality_verified_answers "
        "SET review_due = available_from + 90 WHERE review_due IS NULL"
    )
    op.alter_column("quality_verified_answers", "review_due", nullable=False)
    op.add_column(
        "quality_verified_answers", sa.Column("retired_at", sa.DateTime(timezone=True))
    )
    op.add_column(
        "quality_verified_answers", sa.Column("retired_by", sa.String(length=64))
    )
    op.add_column(
        "quality_verified_answers", sa.Column("retirement_reason", sa.Text())
    )
    op.add_column(
        "quality_verified_answers", sa.Column("reviewed_at", sa.DateTime(timezone=True))
    )
    op.add_column(
        "quality_verified_answers", sa.Column("reviewed_by", sa.String(length=64))
    )
    op.create_index(
        "ix_quality_answers_lifecycle",
        "quality_verified_answers",
        ["review_due", "retired_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_quality_answers_lifecycle", table_name="quality_verified_answers")
    op.drop_column("quality_verified_answers", "retirement_reason")
    op.drop_column("quality_verified_answers", "reviewed_by")
    op.drop_column("quality_verified_answers", "reviewed_at")
    op.drop_column("quality_verified_answers", "retired_by")
    op.drop_column("quality_verified_answers", "retired_at")
    op.drop_column("quality_verified_answers", "review_due")
    op.drop_column("quality_issues", "closure_reason")
    op.drop_column("quality_issues", "closed_by")
    op.drop_column("quality_issues", "closed_at")
    op.drop_constraint(
        "uq_quality_answers_issue_revision", "quality_verified_answers", type_="unique"
    )
    op.drop_column("quality_verified_answers", "revision_number")
    op.create_unique_constraint(
        "uq_quality_answers_issue", "quality_verified_answers", ["issue_id"]
    )

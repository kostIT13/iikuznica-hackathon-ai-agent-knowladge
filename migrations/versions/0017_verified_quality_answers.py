"""Add reviewed and published source-backed answers."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0017"
down_revision = "0016"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_constraint("ck_quality_issues_state", "quality_issues", type_="check")
    op.create_check_constraint(
        "ck_quality_issues_state",
        "quality_issues",
        "state IN ('open', 'dismissed', 'published')",
    )
    op.create_table(
        "quality_verified_answers",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("issue_id", sa.Uuid(), nullable=False),
        sa.Column("question_key", sa.String(length=64), nullable=False),
        sa.Column("question", sa.Text(), nullable=False),
        sa.Column("answer", sa.Text(), nullable=False),
        sa.Column(
            "citation_ids", postgresql.JSONB(astext_type=sa.Text()), nullable=False
        ),
        sa.Column("profiles", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("published_by", sa.String(length=64), nullable=False),
        sa.Column("available_from", sa.Date(), nullable=False),
        sa.Column(
            "published_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("clock_timestamp()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["issue_id"], ["quality_issues.id"], ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("issue_id", name="uq_quality_answers_issue"),
        sa.CheckConstraint(
            "length(btrim(answer)) > 0", name="ck_quality_answers_nonempty"
        ),
        sa.CheckConstraint(
            "jsonb_typeof(citation_ids) = 'array' AND "
            "jsonb_array_length(citation_ids) BETWEEN 1 AND 8",
            name="ck_quality_answers_citations",
        ),
        sa.CheckConstraint(
            "jsonb_typeof(profiles) = 'array' AND jsonb_array_length(profiles) > 0 "
            'AND profiles <@ \'["employee", "specialist"]\'::jsonb',
            name="ck_quality_answers_profiles",
        ),
    )
    op.create_index(
        "ix_quality_answers_question_key",
        "quality_verified_answers",
        ["question_key", "published_at"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_quality_answers_question_key", table_name="quality_verified_answers"
    )
    op.drop_table("quality_verified_answers")
    op.execute("UPDATE quality_issues SET state = 'open' WHERE state = 'published'")
    op.drop_constraint("ck_quality_issues_state", "quality_issues", type_="check")
    op.create_check_constraint(
        "ck_quality_issues_state",
        "quality_issues",
        "state IN ('open', 'dismissed')",
    )

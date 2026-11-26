"""Add expert decisions and immutable reviewed drafts for process stages."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0013"
down_revision = "0012"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("process_stage_candidates", sa.Column("reviewed_drafts", JSONB()))
    op.add_column("process_stage_candidates", sa.Column("decision_note", sa.Text()))
    op.add_column(
        "process_stage_candidates",
        sa.Column(
            "state",
            sa.String(length=16),
            server_default="pending",
            nullable=False,
        ),
    )
    op.add_column(
        "process_stage_candidates",
        sa.Column("decided_at", sa.DateTime(timezone=True)),
    )
    op.add_column(
        "process_stage_candidates", sa.Column("decided_by", sa.String(length=64))
    )
    op.create_check_constraint(
        "ck_process_stage_state",
        "process_stage_candidates",
        "state IN ('pending', 'approved', 'rejected')",
    )
    op.create_check_constraint(
        "ck_process_stage_decision_state",
        "process_stage_candidates",
        "(state = 'pending' AND decided_at IS NULL AND decided_by IS NULL "
        "AND reviewed_drafts IS NULL) OR "
        "(state = 'approved' AND decided_at IS NOT NULL AND decided_by IS NOT NULL "
        "AND reviewed_drafts IS NOT NULL) OR "
        "(state = 'rejected' AND decided_at IS NOT NULL AND decided_by IS NOT NULL "
        "AND reviewed_drafts IS NULL)",
    )


def downgrade() -> None:
    op.drop_constraint(
        "ck_process_stage_decision_state",
        "process_stage_candidates",
        type_="check",
    )
    op.drop_constraint(
        "ck_process_stage_state", "process_stage_candidates", type_="check"
    )
    op.drop_column("process_stage_candidates", "decided_by")
    op.drop_column("process_stage_candidates", "decided_at")
    op.drop_column("process_stage_candidates", "state")
    op.drop_column("process_stage_candidates", "decision_note")
    op.drop_column("process_stage_candidates", "reviewed_drafts")

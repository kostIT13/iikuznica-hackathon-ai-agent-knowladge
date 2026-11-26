"""Add reviewed metadata values and enforce auditable decisions."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("metadata_candidates", sa.Column("reviewed_draft", JSONB))
    op.add_column("metadata_candidates", sa.Column("decision_note", sa.Text()))
    op.create_check_constraint(
        "ck_metadata_candidates_decision_state",
        "metadata_candidates",
        "(state = 'pending' AND decided_at IS NULL AND decided_by IS NULL "
        "AND reviewed_draft IS NULL) OR "
        "(state = 'approved' AND decided_at IS NOT NULL AND decided_by IS NOT NULL "
        "AND reviewed_draft IS NOT NULL) OR "
        "(state = 'rejected' AND decided_at IS NOT NULL AND decided_by IS NOT NULL "
        "AND reviewed_draft IS NULL)",
    )


def downgrade() -> None:
    op.drop_constraint(
        "ck_metadata_candidates_decision_state", "metadata_candidates", type_="check"
    )
    op.drop_column("metadata_candidates", "decision_note")
    op.drop_column("metadata_candidates", "reviewed_draft")

"""Apply reviewed metadata with before/after audit snapshots."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("document_versions", sa.Column("document_type", sa.String(250)))
    op.add_column("document_versions", sa.Column("document_number", sa.String(100)))
    op.add_column("document_versions", sa.Column("document_status", sa.String(16)))
    op.create_check_constraint(
        "ck_document_versions_document_status",
        "document_versions",
        "document_status IS NULL OR document_status IN "
        "('draft', 'active', 'archived', 'cancelled')",
    )
    op.create_table(
        "metadata_applications",
        sa.Column("id", sa.Uuid, primary_key=True),
        sa.Column(
            "candidate_id",
            sa.Uuid,
            sa.ForeignKey("metadata_candidates.id", ondelete="RESTRICT"),
            nullable=False,
            unique=True,
        ),
        sa.Column(
            "version_id",
            sa.String(100),
            sa.ForeignKey("document_versions.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("source_sha256", sa.String(64), nullable=False),
        sa.Column("before_values", JSONB, nullable=False),
        sa.Column("applied_values", JSONB, nullable=False),
        sa.Column("applied_by", sa.String(64), nullable=False),
        sa.Column(
            "applied_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.clock_timestamp(),
        ),
    )
    op.drop_constraint(
        "ck_metadata_candidates_state", "metadata_candidates", type_="check"
    )
    op.drop_constraint(
        "ck_metadata_candidates_decision_state",
        "metadata_candidates",
        type_="check",
    )
    op.create_check_constraint(
        "ck_metadata_candidates_state",
        "metadata_candidates",
        "state IN ('pending', 'approved', 'rejected', 'applied')",
    )
    op.create_check_constraint(
        "ck_metadata_candidates_decision_state",
        "metadata_candidates",
        "(state = 'pending' AND decided_at IS NULL AND decided_by IS NULL "
        "AND reviewed_draft IS NULL) OR "
        "(state IN ('approved', 'applied') AND decided_at IS NOT NULL "
        "AND decided_by IS NOT NULL AND reviewed_draft IS NOT NULL) OR "
        "(state = 'rejected' AND decided_at IS NOT NULL AND decided_by IS NOT NULL "
        "AND reviewed_draft IS NULL)",
    )


def downgrade() -> None:
    op.drop_constraint(
        "ck_metadata_candidates_state", "metadata_candidates", type_="check"
    )
    op.drop_constraint(
        "ck_metadata_candidates_decision_state",
        "metadata_candidates",
        type_="check",
    )
    op.execute(
        "UPDATE metadata_candidates SET state = 'approved' WHERE state = 'applied'"
    )
    op.create_check_constraint(
        "ck_metadata_candidates_state",
        "metadata_candidates",
        "state IN ('pending', 'approved', 'rejected')",
    )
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
    op.drop_table("metadata_applications")
    op.drop_constraint(
        "ck_document_versions_document_status", "document_versions", type_="check"
    )
    op.drop_column("document_versions", "document_status")
    op.drop_column("document_versions", "document_number")
    op.drop_column("document_versions", "document_type")

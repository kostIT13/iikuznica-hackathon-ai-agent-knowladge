"""Add source ownership and conservative duplicate review records."""

import sqlalchemy as sa
from alembic import op

revision = "0015"
down_revision = "0014"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("documents", sa.Column("owner_id", sa.String(length=200)))
    op.add_column("documents", sa.Column("source_system", sa.String(length=100)))
    op.add_column("documents", sa.Column("external_id", sa.String(length=300)))
    op.create_check_constraint(
        "ck_documents_source_identity_pair",
        "documents",
        "(source_system IS NULL) = (external_id IS NULL)",
    )
    op.create_index(
        "uq_documents_source_identity",
        "documents",
        ["source_system", "external_id"],
        unique=True,
        postgresql_where=sa.text(
            "source_system IS NOT NULL AND external_id IS NOT NULL"
        ),
    )
    op.create_table(
        "document_duplicate_candidates",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("left_version_id", sa.String(length=100), nullable=False),
        sa.Column("right_version_id", sa.String(length=100), nullable=False),
        sa.Column("source_sha256", sa.String(length=64), nullable=False),
        sa.Column(
            "state", sa.String(length=20), server_default="pending", nullable=False
        ),
        sa.Column(
            "detected_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("clock_timestamp()"),
            nullable=False,
        ),
        sa.Column("decided_at", sa.DateTime(timezone=True)),
        sa.Column("decided_by", sa.String(length=64)),
        sa.Column("decision_note", sa.String(length=1000)),
        sa.ForeignKeyConstraint(
            ["left_version_id"], ["document_versions.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["right_version_id"], ["document_versions.id"], ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "left_version_id", "right_version_id", name="uq_document_duplicate_pair"
        ),
        sa.CheckConstraint(
            "left_version_id <> right_version_id",
            name="ck_document_duplicate_pair_distinct",
        ),
        sa.CheckConstraint(
            "state IN ('pending', 'same_content', 'keep_separate')",
            name="ck_document_duplicate_state",
        ),
        sa.CheckConstraint(
            "(state = 'pending' AND decided_at IS NULL AND decided_by IS NULL) OR "
            "(state <> 'pending' AND decided_at IS NOT NULL AND decided_by IS NOT NULL)",
            name="ck_document_duplicate_decision_audit",
        ),
    )
    op.create_index(
        "ix_document_duplicate_state",
        "document_duplicate_candidates",
        ["state", "detected_at"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_document_duplicate_state", table_name="document_duplicate_candidates"
    )
    op.drop_table("document_duplicate_candidates")
    op.drop_index("uq_documents_source_identity", table_name="documents")
    op.drop_constraint("ck_documents_source_identity_pair", "documents", type_="check")
    op.drop_column("documents", "external_id")
    op.drop_column("documents", "source_system")
    op.drop_column("documents", "owner_id")

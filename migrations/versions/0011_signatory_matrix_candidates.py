"""Store extracted signing-matrix drafts separately from active rules."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0011"
down_revision = "0010"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "signatory_matrix_candidates",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("version_id", sa.String(length=100), nullable=False),
        sa.Column("source_sha256", sa.String(length=64), nullable=False),
        sa.Column("prompt_version", sa.String(length=40), nullable=False),
        sa.Column("schema_version", sa.Integer(), nullable=False),
        sa.Column("model", sa.String(length=200), nullable=False),
        sa.Column("draft", JSONB(), nullable=False),
        sa.Column("parse_issues", JSONB(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("clock_timestamp()"),
            nullable=False,
        ),
        sa.CheckConstraint("schema_version > 0", name="ck_signatory_candidate_schema"),
        sa.ForeignKeyConstraint(
            ["version_id"], ["document_versions.id"], ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "version_id",
            "source_sha256",
            "model",
            "prompt_version",
            "schema_version",
            name="uq_signatory_candidate_source_prompt_schema",
        ),
    )
    op.create_index(
        "ix_signatory_matrix_candidates_version_created",
        "signatory_matrix_candidates",
        ["version_id", "created_at"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_signatory_matrix_candidates_version_created",
        table_name="signatory_matrix_candidates",
    )
    op.drop_table("signatory_matrix_candidates")

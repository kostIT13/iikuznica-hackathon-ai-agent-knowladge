"""Create the document registry, grants, and demo sessions."""

import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "documents",
        sa.Column("id", sa.String(100), primary_key=True),
        sa.Column("title", sa.String(500), nullable=False),
        sa.Column("number", sa.String(100)),
    )
    op.create_table(
        "document_versions",
        sa.Column("id", sa.String(100), primary_key=True),
        sa.Column(
            "document_id",
            sa.String(100),
            sa.ForeignKey("documents.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("effective_from", sa.Date, nullable=False),
        sa.Column("effective_to", sa.Date),
        sa.Column(
            "replaces_id",
            sa.String(100),
            sa.ForeignKey("document_versions.id", ondelete="SET NULL"),
        ),
        sa.Column("source_path", sa.Text, nullable=False),
        sa.Column("published", sa.Boolean, nullable=False, server_default=sa.false()),
        sa.CheckConstraint(
            "effective_to IS NULL OR effective_from < effective_to",
            name="ck_document_versions_effective_interval",
        ),
    )
    op.create_table(
        "document_acl",
        sa.Column(
            "document_id",
            sa.String(100),
            sa.ForeignKey("documents.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("profile", sa.String(16), primary_key=True),
        sa.CheckConstraint(
            "profile IN ('employee', 'specialist')", name="ck_document_acl_profile"
        ),
    )
    op.create_table(
        "chunks",
        sa.Column("id", sa.Uuid, primary_key=True),
        sa.Column(
            "version_id",
            sa.String(100),
            sa.ForeignKey("document_versions.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("position", sa.Integer, nullable=False),
        sa.Column("section", sa.String(200)),
        sa.Column("page", sa.Integer),
        sa.Column("excerpt", sa.Text, nullable=False),
        sa.CheckConstraint("position >= 0", name="ck_chunks_position"),
        sa.CheckConstraint("page IS NULL OR page >= 1", name="ck_chunks_page"),
        sa.CheckConstraint(
            "page IS NOT NULL OR (section IS NOT NULL AND length(btrim(section)) > 0)",
            name="ck_chunks_locator",
        ),
        sa.CheckConstraint(
            "length(btrim(excerpt)) > 0 AND length(excerpt) <= 6000",
            name="ck_chunks_excerpt",
        ),
        sa.UniqueConstraint(
            "version_id", "position", name="uq_chunks_version_position"
        ),
    )
    op.create_table(
        "demo_sessions",
        sa.Column("token_hash", sa.String(64), primary_key=True),
        sa.Column("profile", sa.String(16), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "profile IN ('employee', 'specialist')", name="ck_demo_sessions_profile"
        ),
    )


def downgrade() -> None:
    op.drop_table("demo_sessions")
    op.drop_table("chunks")
    op.drop_table("document_acl")
    op.drop_table("document_versions")
    op.drop_table("documents")

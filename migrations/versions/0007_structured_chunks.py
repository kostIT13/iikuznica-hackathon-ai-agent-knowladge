"""Add versioned parent-child chunks and preserved index context."""

import sqlalchemy as sa
from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "document_versions",
        sa.Column("chunking_version", sa.Integer(), server_default="1", nullable=False),
    )
    op.add_column("chunks", sa.Column("parent_chunk_id", sa.Uuid(), nullable=True))
    op.add_column("chunks", sa.Column("subsection", sa.String(500), nullable=True))
    op.add_column("chunks", sa.Column("table_rows", sa.String(100), nullable=True))
    op.add_column("chunks", sa.Column("index_text", sa.Text(), nullable=True))
    op.create_foreign_key(
        "fk_chunks_parent_chunk_id_chunks",
        "chunks",
        "chunks",
        ["parent_chunk_id"],
        ["id"],
        ondelete="CASCADE",
    )


def downgrade() -> None:
    op.execute("DELETE FROM chunks WHERE parent_chunk_id IS NOT NULL")
    op.drop_constraint("fk_chunks_parent_chunk_id_chunks", "chunks", type_="foreignkey")
    op.drop_column("chunks", "index_text")
    op.drop_column("chunks", "table_rows")
    op.drop_column("chunks", "subsection")
    op.drop_column("chunks", "parent_chunk_id")
    op.drop_column("document_versions", "chunking_version")

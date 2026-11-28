"""Add a Russian full-text index for embedding-free search."""

from alembic import op

revision = "0021"
down_revision = "0020"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        "CREATE INDEX ix_chunks_index_text_russian_gin ON chunks "
        "USING gin (to_tsvector('russian', coalesce(index_text, '')))"
    )


def downgrade() -> None:
    op.execute("DROP INDEX ix_chunks_index_text_russian_gin")

"""Add versioned process graphs and exact chunk locators for their evidence."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0014"
down_revision = "0013"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("chunks", sa.Column("locator_part", sa.Integer()))
    op.create_check_constraint(
        "ck_chunks_locator_part",
        "chunks",
        "locator_part IS NULL OR locator_part >= 1",
    )
    op.create_index(
        "uq_chunks_version_locator_part",
        "chunks",
        [
            "version_id",
            sa.text("coalesce(section, '')"),
            sa.text("coalesce(page, 0)"),
            "locator_part",
        ],
        unique=True,
        postgresql_where=sa.text(
            "parent_chunk_id IS NOT NULL AND locator_part IS NOT NULL"
        ),
    )
    op.create_table(
        "process_graphs",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("document_id", sa.String(length=100), nullable=False),
        sa.Column("version_id", sa.String(length=100), nullable=False),
        sa.Column("candidate_id", sa.Uuid(), nullable=False),
        sa.Column("source_sha256", sa.String(length=64), nullable=False),
        sa.Column("published_by", sa.String(length=64), nullable=False),
        sa.Column(
            "published_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("clock_timestamp()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["document_id"], ["documents.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["version_id"], ["document_versions.id"], ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["candidate_id"], ["process_stage_candidates.id"], ondelete="RESTRICT"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("candidate_id", name="uq_process_graph_candidate"),
        sa.UniqueConstraint("version_id", name="uq_process_graph_version"),
    )
    op.create_index("ix_process_graphs_document", "process_graphs", ["document_id"])
    op.create_table(
        "process_graph_stages",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("graph_id", sa.Uuid(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("section", sa.String(length=200), nullable=False),
        sa.Column("locator_part", sa.Integer(), nullable=False),
        sa.Column("page", sa.Integer()),
        sa.Column("stage_name", sa.String(length=500), nullable=False),
        sa.Column("process_scope", sa.String(length=500)),
        sa.Column("facts", JSONB(), nullable=False),
        sa.Column("evidence_chunk_ids", JSONB(), nullable=False),
        sa.ForeignKeyConstraint(
            ["graph_id"], ["process_graphs.id"], ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "graph_id", "position", name="uq_process_graph_stage_position"
        ),
        sa.CheckConstraint("position >= 0", name="ck_process_graph_stage_position"),
        sa.CheckConstraint("locator_part >= 1", name="ck_process_graph_stage_part"),
        sa.CheckConstraint(
            "page IS NULL OR page >= 1", name="ck_process_graph_stage_page"
        ),
    )
    op.create_index(
        "ix_process_graph_stages_locator",
        "process_graph_stages",
        ["graph_id", "section", "locator_part"],
    )


def downgrade() -> None:
    op.drop_index("ix_process_graph_stages_locator", table_name="process_graph_stages")
    op.drop_table("process_graph_stages")
    op.drop_index("ix_process_graphs_document", table_name="process_graphs")
    op.drop_table("process_graphs")
    op.drop_index("uq_chunks_version_locator_part", table_name="chunks")
    op.drop_constraint("ck_chunks_locator_part", "chunks", type_="check")
    op.drop_column("chunks", "locator_part")

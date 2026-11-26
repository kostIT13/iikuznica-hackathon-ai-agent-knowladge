"""Persistence schema for explicitly published process-stage graphs."""

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

from ai_kuznica.documents.adapters.postgres.schema import metadata

process_graphs = sa.Table(
    "process_graphs",
    metadata,
    sa.Column("id", sa.Uuid, primary_key=True),
    sa.Column(
        "document_id",
        sa.ForeignKey("documents.id", ondelete="CASCADE"),
        nullable=False,
    ),
    sa.Column(
        "version_id",
        sa.ForeignKey("document_versions.id", ondelete="RESTRICT"),
        nullable=False,
        unique=True,
    ),
    sa.Column(
        "candidate_id",
        sa.ForeignKey("process_stage_candidates.id", ondelete="RESTRICT"),
        nullable=False,
        unique=True,
    ),
    sa.Column("source_sha256", sa.String(64), nullable=False),
    sa.Column("published_by", sa.String(64), nullable=False),
    sa.Column(
        "published_at",
        sa.DateTime(timezone=True),
        nullable=False,
        server_default=sa.func.clock_timestamp(),
    ),
    sa.Index("ix_process_graphs_document", "document_id"),
)

process_graph_stages = sa.Table(
    "process_graph_stages",
    metadata,
    sa.Column("id", sa.Uuid, primary_key=True),
    sa.Column(
        "graph_id",
        sa.ForeignKey("process_graphs.id", ondelete="CASCADE"),
        nullable=False,
    ),
    sa.Column("position", sa.Integer, nullable=False),
    sa.Column("section", sa.String(200), nullable=False),
    sa.Column("locator_part", sa.Integer, nullable=False),
    sa.Column("page", sa.Integer),
    sa.Column("stage_name", sa.String(500), nullable=False),
    sa.Column("process_scope", sa.String(500)),
    sa.Column("facts", JSONB, nullable=False),
    sa.Column("evidence_chunk_ids", JSONB, nullable=False),
    sa.CheckConstraint("position >= 0", name="ck_process_graph_stage_position"),
    sa.CheckConstraint("locator_part >= 1", name="ck_process_graph_stage_part"),
    sa.CheckConstraint("page IS NULL OR page >= 1", name="ck_process_graph_stage_page"),
    sa.UniqueConstraint("graph_id", "position", name="uq_process_graph_stage_position"),
    sa.Index("ix_process_graph_stages_locator", "graph_id", "section", "locator_part"),
)

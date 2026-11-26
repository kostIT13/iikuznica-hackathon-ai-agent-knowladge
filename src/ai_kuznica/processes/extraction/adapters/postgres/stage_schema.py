"""Persistence schema for process-stage extraction candidates."""

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

from ai_kuznica.documents.adapters.postgres.schema import metadata

process_stage_candidates = sa.Table(
    "process_stage_candidates",
    metadata,
    sa.Column("id", sa.Uuid, primary_key=True),
    sa.Column(
        "version_id",
        sa.ForeignKey("document_versions.id", ondelete="CASCADE"),
        nullable=False,
    ),
    sa.Column("source_sha256", sa.String(64), nullable=False),
    sa.Column("prompt_version", sa.String(40), nullable=False),
    sa.Column("schema_version", sa.Integer, nullable=False),
    sa.Column("model", sa.String(200), nullable=False),
    sa.Column("drafts", JSONB, nullable=False),
    sa.Column("parse_issues", JSONB, nullable=False),
    sa.Column(
        "created_at",
        sa.DateTime(timezone=True),
        nullable=False,
        server_default=sa.func.clock_timestamp(),
    ),
    sa.CheckConstraint("schema_version > 0", name="ck_process_stage_schema"),
    sa.UniqueConstraint(
        "version_id",
        "source_sha256",
        "model",
        "prompt_version",
        "schema_version",
        name="uq_process_stage_source_prompt_schema",
    ),
)

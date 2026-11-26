import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

from ai_kuznica.documents.adapters.postgres.schema import metadata

metadata_candidates = sa.Table(
    "metadata_candidates",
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
    sa.Column("draft", JSONB, nullable=False),
    sa.Column("state", sa.String(16), nullable=False, server_default="pending"),
    sa.Column(
        "created_at",
        sa.DateTime(timezone=True),
        nullable=False,
        server_default=sa.func.clock_timestamp(),
    ),
    sa.Column("decided_at", sa.DateTime(timezone=True)),
    sa.Column("decided_by", sa.String(64)),
    sa.CheckConstraint(
        "state IN ('pending', 'approved', 'rejected')",
        name="ck_metadata_candidates_state",
    ),
    sa.CheckConstraint(
        "schema_version > 0", name="ck_metadata_candidates_schema_version"
    ),
    sa.UniqueConstraint(
        "version_id",
        "source_sha256",
        "model",
        "prompt_version",
        "schema_version",
        name="uq_metadata_candidates_source_prompt_schema",
    ),
)

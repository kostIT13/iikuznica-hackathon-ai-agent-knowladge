from sqlalchemy import (
    CheckConstraint,
    Column,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    MetaData,
    String,
    Table,
    Text,
    UniqueConstraint,
    Uuid,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB

metadata = MetaData()

issues = Table(
    "quality_issues",
    metadata,
    Column("id", Uuid, primary_key=True),
    Column("run_id", Uuid, nullable=False),
    Column("conversation_id", Uuid, nullable=False),
    Column("owner", String(64), nullable=False),
    Column("question", Text, nullable=False),
    Column("reason", String(32), nullable=False),
    Column(
        "source_chunk_ids", JSONB, nullable=False, server_default=text("'[]'::jsonb")
    ),
    Column("state", String(16), nullable=False, server_default="open"),
    Column("closed_at", DateTime(timezone=True)),
    Column("closed_by", String(64)),
    Column("closure_reason", Text),
    Column(
        "created_at",
        DateTime(timezone=True),
        nullable=False,
        server_default=func.clock_timestamp(),
    ),
    UniqueConstraint("run_id", name="uq_quality_issues_run"),
    CheckConstraint(
        "reason IN ('insufficient_evidence', 'conflicting_sources')",
        name="ck_quality_issues_reason",
    ),
    CheckConstraint(
        "state IN ('open', 'dismissed', 'published')", name="ck_quality_issues_state"
    ),
    Index("ix_quality_issues_state_created", "state", "created_at", "id"),
)

answers = Table(
    "quality_verified_answers",
    metadata,
    Column("id", Uuid, primary_key=True),
    Column(
        "issue_id",
        ForeignKey("quality_issues.id", ondelete="CASCADE"),
        nullable=False,
    ),
    Column("revision_number", Integer, nullable=False, server_default="1"),
    Column("question_key", String(64), nullable=False),
    Column("question", Text, nullable=False),
    Column("answer", Text, nullable=False),
    Column("citation_ids", JSONB, nullable=False),
    Column("profiles", JSONB, nullable=False),
    Column("published_by", String(64), nullable=False),
    Column("available_from", Date, nullable=False),
    Column("review_due", Date, nullable=False),
    Column("retired_at", DateTime(timezone=True)),
    Column("retired_by", String(64)),
    Column("retirement_reason", Text),
    Column("reviewed_at", DateTime(timezone=True)),
    Column("reviewed_by", String(64)),
    Column(
        "published_at",
        DateTime(timezone=True),
        nullable=False,
        server_default=func.clock_timestamp(),
    ),
    UniqueConstraint("issue_id", "revision_number", name="uq_quality_answers_issue_revision"),
    CheckConstraint("length(btrim(answer)) > 0", name="ck_quality_answers_nonempty"),
    CheckConstraint(
        "jsonb_typeof(citation_ids) = 'array' AND "
        "jsonb_array_length(citation_ids) BETWEEN 1 AND 8",
        name="ck_quality_answers_citations",
    ),
    CheckConstraint(
        "jsonb_typeof(profiles) = 'array' AND jsonb_array_length(profiles) > 0 "
        'AND profiles <@ \'["employee", "specialist"]\'::jsonb',
        name="ck_quality_answers_profiles",
    ),
    Index("ix_quality_answers_question_key", "question_key", "published_at"),
    Index("ix_quality_answers_lifecycle", "review_due", "retired_at"),
)

from sqlalchemy import (
    CheckConstraint,
    Column,
    DateTime,
    Index,
    MetaData,
    String,
    Table,
    Text,
    UniqueConstraint,
    Uuid,
    func,
)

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
    Column("state", String(16), nullable=False, server_default="open"),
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
    CheckConstraint("state IN ('open', 'dismissed')", name="ck_quality_issues_state"),
    Index("ix_quality_issues_state_created", "state", "created_at", "id"),
)

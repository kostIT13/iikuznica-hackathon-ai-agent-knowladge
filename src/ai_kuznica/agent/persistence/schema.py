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
from sqlalchemy.dialects.postgresql import JSONB

metadata = MetaData()

runs = Table(
    "chat_runs",
    metadata,
    Column("id", Uuid, primary_key=True),
    Column("owner", String(64), nullable=False),
    Column("client_message_id", Uuid, nullable=False),
    Column("conversation_id", Uuid, nullable=False),
    Column("request_hash", String(64), nullable=False),
    Column("result", JSONB),
    Column("question", Text),
    Column("vote", String(4)),
    Column("status", String(16), nullable=False, server_default="completed"),
    Column("error_code", String(48)),
    Column(
        "started_at",
        DateTime(timezone=True),
        nullable=False,
        server_default=func.clock_timestamp(),
    ),
    Column("finished_at", DateTime(timezone=True)),
    Column(
        "created_at",
        DateTime(timezone=True),
        nullable=False,
        server_default=func.clock_timestamp(),
    ),
    UniqueConstraint("owner", "client_message_id", name="uq_chat_runs_owner_message"),
    Index("ix_chat_runs_conversation", "owner", "conversation_id", "created_at"),
    CheckConstraint("vote IN ('up', 'down')", name="ck_chat_runs_vote"),
    CheckConstraint(
        "status IN ('running', 'completed', 'failed', 'cancelled')",
        name="ck_chat_runs_status",
    ),
    CheckConstraint(
        "(status = 'running' AND result IS NULL AND finished_at IS NULL) OR "
        "(status = 'completed' AND result IS NOT NULL AND finished_at IS NOT NULL) OR "
        "(status IN ('failed', 'cancelled') AND result IS NULL AND finished_at IS NOT NULL)",
        name="ck_chat_runs_terminal_state",
    ),
)

failures = Table(
    "chat_failures",
    metadata,
    Column("owner", String(64), primary_key=True),
    Column("client_message_id", Uuid, primary_key=True),
    Column("question", Text),
    Column(
        "created_at",
        DateTime(timezone=True),
        nullable=False,
        server_default=func.clock_timestamp(),
    ),
)

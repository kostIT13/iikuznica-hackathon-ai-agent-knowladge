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
    Column("result", JSONB, nullable=False),
    Column("question", Text),
    Column("vote", String(4)),
    Column(
        "created_at",
        DateTime(timezone=True),
        nullable=False,
        server_default=func.clock_timestamp(),
    ),
    UniqueConstraint("owner", "client_message_id", name="uq_chat_runs_owner_message"),
    Index("ix_chat_runs_conversation", "owner", "conversation_id", "created_at"),
    CheckConstraint("vote IN ('up', 'down')", name="ck_chat_runs_vote"),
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

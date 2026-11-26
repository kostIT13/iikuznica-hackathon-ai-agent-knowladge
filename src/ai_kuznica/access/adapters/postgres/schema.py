from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    MetaData,
    String,
    Table,
    UniqueConstraint,
    Uuid,
    false,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB

metadata = MetaData()

identities = Table(
    "access_identities",
    metadata,
    Column("id", Uuid, primary_key=True),
    Column("issuer", String(500), nullable=False),
    Column("subject", String(500), nullable=False),
    Column("groups", JSONB, nullable=False, server_default=text("'[]'::jsonb")),
    Column("profile", String(16), nullable=False),
    Column("active", Boolean, nullable=False, server_default=false()),
    Column(
        "last_authenticated_at",
        DateTime(timezone=True),
        nullable=False,
        server_default=func.clock_timestamp(),
    ),
    CheckConstraint(
        "profile IN ('employee', 'specialist')", name="ck_access_identities_profile"
    ),
    CheckConstraint(
        "jsonb_typeof(groups) = 'array'", name="ck_access_identities_groups"
    ),
    UniqueConstraint("issuer", "subject", name="uq_access_identity_issuer_subject"),
)

sessions = Table(
    "demo_sessions",
    metadata,
    Column("token_hash", String(64), primary_key=True),
    Column("profile", String(16), nullable=False),
    Column("expires_at", DateTime(timezone=True), nullable=False),
    Column(
        "identity_id",
        ForeignKey(
            "access_identities.id",
            ondelete="CASCADE",
            name="fk_demo_sessions_identity_id_access_identities",
        ),
    ),
    CheckConstraint(
        "profile IN ('employee', 'specialist')", name="ck_demo_sessions_profile"
    ),
)

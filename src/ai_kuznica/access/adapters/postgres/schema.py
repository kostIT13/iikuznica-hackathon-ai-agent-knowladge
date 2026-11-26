from sqlalchemy import CheckConstraint, Column, DateTime, MetaData, String, Table

metadata = MetaData()
sessions = Table(
    "demo_sessions",
    metadata,
    Column("token_hash", String(64), primary_key=True),
    Column("profile", String(16), nullable=False),
    Column("expires_at", DateTime(timezone=True), nullable=False),
    CheckConstraint(
        "profile IN ('employee', 'specialist')", name="ck_demo_sessions_profile"
    ),
)

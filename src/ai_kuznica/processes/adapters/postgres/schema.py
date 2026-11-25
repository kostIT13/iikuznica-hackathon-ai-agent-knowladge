from sqlalchemy import CheckConstraint, Column, ForeignKey, Numeric, String, Table

from ai_kuznica.documents.adapters.postgres.schema import metadata

processes = Table(
    "processes",
    metadata,
    Column("id", String(100), primary_key=True),
    Column("contract_type", String(100), nullable=False),
    Column("legal_entity", String(250), nullable=False),
)
process_profiles = Table(
    "process_profiles",
    metadata,
    Column(
        "process_id", ForeignKey("processes.id", ondelete="CASCADE"), primary_key=True
    ),
    Column("profile", String(16), primary_key=True),
    CheckConstraint(
        "profile IN ('employee', 'specialist')", name="ck_process_profiles_profile"
    ),
)
signatory_rules = Table(
    "signatory_rules",
    metadata,
    Column("id", String(100), primary_key=True),
    Column(
        "process_id", ForeignKey("processes.id", ondelete="CASCADE"), nullable=False
    ),
    Column("role", String(250), nullable=False),
    Column("min_amount", Numeric(24, 2)),
    Column("chunk_id", ForeignKey("chunks.id", ondelete="RESTRICT"), nullable=False),
    Column("overrides_id", ForeignKey("signatory_rules.id", ondelete="SET NULL")),
    CheckConstraint("min_amount >= 0", name="ck_signatory_rules_min_amount"),
)

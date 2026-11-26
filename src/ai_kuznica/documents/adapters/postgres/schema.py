from sqlalchemy import (
    Boolean,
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
    false,
    text,
)

metadata = MetaData()

documents = Table(
    "documents",
    metadata,
    Column("id", String(100), primary_key=True),
    Column("title", String(500), nullable=False),
    Column("number", String(100)),
    Column("owner_id", String(200)),
    Column("source_system", String(100)),
    Column("external_id", String(300)),
    CheckConstraint(
        "(source_system IS NULL) = (external_id IS NULL)",
        name="ck_documents_source_identity_pair",
    ),
    Index(
        "uq_documents_source_identity",
        "source_system",
        "external_id",
        unique=True,
        postgresql_where=text("source_system IS NOT NULL AND external_id IS NOT NULL"),
    ),
)

document_versions = Table(
    "document_versions",
    metadata,
    Column("id", String(100), primary_key=True),
    Column(
        "document_id", ForeignKey("documents.id", ondelete="CASCADE"), nullable=False
    ),
    Column("effective_from", Date, nullable=False),
    Column("effective_to", Date),
    Column("replaces_id", ForeignKey("document_versions.id", ondelete="SET NULL")),
    Column("document_type", String(250)),
    Column("document_number", String(100)),
    Column("document_status", String(16)),
    Column("source_path", Text, nullable=False),
    Column("source_sha256", String(64)),
    Column("chunking_version", Integer, nullable=False, server_default="1"),
    Column("published", Boolean, nullable=False, server_default=false()),
    CheckConstraint(
        "effective_to IS NULL OR effective_from < effective_to",
        name="ck_document_versions_effective_interval",
    ),
    CheckConstraint(
        "document_status IS NULL OR document_status IN "
        "('draft', 'active', 'archived', 'cancelled')",
        name="ck_document_versions_document_status",
    ),
)

document_duplicate_candidates = Table(
    "document_duplicate_candidates",
    metadata,
    Column("id", Uuid, primary_key=True),
    Column(
        "left_version_id",
        ForeignKey("document_versions.id", ondelete="CASCADE"),
        nullable=False,
    ),
    Column(
        "right_version_id",
        ForeignKey("document_versions.id", ondelete="CASCADE"),
        nullable=False,
    ),
    Column("source_sha256", String(64), nullable=False),
    Column("state", String(20), nullable=False, server_default="pending"),
    Column(
        "detected_at",
        DateTime(timezone=True),
        nullable=False,
        server_default=text("clock_timestamp()"),
    ),
    Column("decided_at", DateTime(timezone=True)),
    Column("decided_by", String(64)),
    Column("decision_note", String(1000)),
    CheckConstraint(
        "left_version_id <> right_version_id",
        name="ck_document_duplicate_pair_distinct",
    ),
    CheckConstraint(
        "state IN ('pending', 'same_content', 'keep_separate')",
        name="ck_document_duplicate_state",
    ),
    CheckConstraint(
        "(state = 'pending' AND decided_at IS NULL AND decided_by IS NULL) OR "
        "(state <> 'pending' AND decided_at IS NOT NULL AND decided_by IS NOT NULL)",
        name="ck_document_duplicate_decision_audit",
    ),
    UniqueConstraint(
        "left_version_id", "right_version_id", name="uq_document_duplicate_pair"
    ),
    Index("ix_document_duplicate_state", "state", "detected_at"),
)

document_acl = Table(
    "document_acl",
    metadata,
    Column(
        "document_id", ForeignKey("documents.id", ondelete="CASCADE"), primary_key=True
    ),
    Column("profile", String(16), primary_key=True),
    CheckConstraint(
        "profile IN ('employee', 'specialist')", name="ck_document_acl_profile"
    ),
)

chunks = Table(
    "chunks",
    metadata,
    Column("id", Uuid, primary_key=True),
    Column(
        "version_id",
        ForeignKey("document_versions.id", ondelete="CASCADE"),
        nullable=False,
    ),
    Column("position", Integer, nullable=False),
    Column("section", String(200)),
    Column("page", Integer),
    Column("excerpt", Text, nullable=False),
    Column(
        "parent_chunk_id",
        Uuid,
        ForeignKey(
            "chunks.id",
            ondelete="CASCADE",
            name="fk_chunks_parent_chunk_id_chunks",
        ),
    ),
    Column("subsection", String(500)),
    Column("table_rows", String(100)),
    Column("locator_part", Integer),
    Column("index_text", Text),
    CheckConstraint("position >= 0", name="ck_chunks_position"),
    CheckConstraint("page IS NULL OR page >= 1", name="ck_chunks_page"),
    CheckConstraint(
        "locator_part IS NULL OR locator_part >= 1", name="ck_chunks_locator_part"
    ),
    CheckConstraint(
        "page IS NOT NULL OR (section IS NOT NULL AND length(btrim(section)) > 0)",
        name="ck_chunks_locator",
    ),
    CheckConstraint(
        "length(btrim(excerpt)) > 0 AND length(excerpt) <= 6000",
        name="ck_chunks_excerpt",
    ),
    UniqueConstraint("version_id", "position", name="uq_chunks_version_position"),
    Index(
        "uq_chunks_version_locator_part",
        "version_id",
        text("coalesce(section, '')"),
        text("coalesce(page, 0)"),
        "locator_part",
        unique=True,
        postgresql_where=text(
            "parent_chunk_id IS NOT NULL AND locator_part IS NOT NULL"
        ),
    ),
)

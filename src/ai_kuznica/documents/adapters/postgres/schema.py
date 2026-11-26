from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Column,
    Date,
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

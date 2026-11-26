"""Persist federated identities and dynamically resolve active group grants."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0016"
down_revision = "0015"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "access_identities",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("issuer", sa.String(length=500), nullable=False),
        sa.Column("subject", sa.String(length=500), nullable=False),
        sa.Column(
            "groups", JSONB(), server_default=sa.text("'[]'::jsonb"), nullable=False
        ),
        sa.Column("profile", sa.String(length=16), nullable=False),
        sa.Column("active", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column(
            "last_authenticated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("clock_timestamp()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "issuer", "subject", name="uq_access_identity_issuer_subject"
        ),
        sa.CheckConstraint(
            "profile IN ('employee', 'specialist')",
            name="ck_access_identities_profile",
        ),
        sa.CheckConstraint(
            "jsonb_typeof(groups) = 'array'", name="ck_access_identities_groups"
        ),
    )
    op.add_column("demo_sessions", sa.Column("identity_id", sa.Uuid()))
    op.create_foreign_key(
        "fk_demo_sessions_identity_id_access_identities",
        "demo_sessions",
        "access_identities",
        ["identity_id"],
        ["id"],
        ondelete="CASCADE",
    )
    op.create_index("ix_demo_sessions_identity", "demo_sessions", ["identity_id"])


def downgrade() -> None:
    op.drop_index("ix_demo_sessions_identity", table_name="demo_sessions")
    op.drop_constraint(
        "fk_demo_sessions_identity_id_access_identities",
        "demo_sessions",
        type_="foreignkey",
    )
    op.drop_column("demo_sessions", "identity_id")
    op.drop_table("access_identities")

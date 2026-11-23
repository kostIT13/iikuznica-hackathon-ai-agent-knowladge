"""Store processes, audience coverage, and rules backed by citations."""

import sqlalchemy as sa
from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "processes",
        sa.Column("id", sa.String(100), primary_key=True),
        sa.Column("contract_type", sa.String(100), nullable=False),
        sa.Column("legal_entity", sa.String(250), nullable=False),
    )
    op.create_table(
        "process_profiles",
        sa.Column(
            "process_id",
            sa.String(100),
            sa.ForeignKey("processes.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("profile", sa.String(16), primary_key=True),
        sa.CheckConstraint(
            "profile IN ('employee', 'specialist')", name="ck_process_profiles_profile"
        ),
    )
    op.create_table(
        "signatory_rules",
        sa.Column("id", sa.String(100), primary_key=True),
        sa.Column(
            "process_id",
            sa.String(100),
            sa.ForeignKey("processes.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("role", sa.String(250), nullable=False),
        sa.Column("min_amount", sa.Numeric(24, 2)),
        sa.Column(
            "chunk_id",
            sa.Uuid,
            sa.ForeignKey("chunks.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "overrides_id",
            sa.String(100),
            sa.ForeignKey("signatory_rules.id", ondelete="SET NULL"),
        ),
        sa.CheckConstraint("min_amount >= 0", name="ck_signatory_rules_min_amount"),
    )


def downgrade() -> None:
    op.drop_table("signatory_rules")
    op.drop_table("process_profiles")
    op.drop_table("processes")

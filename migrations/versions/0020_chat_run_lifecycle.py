"""Add durable lifecycle fields to chat runs."""

import sqlalchemy as sa
from alembic import op

revision = "0020"
down_revision = "0019"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "chat_runs",
        sa.Column(
            "status", sa.String(length=16), server_default="completed", nullable=False
        ),
    )
    op.add_column("chat_runs", sa.Column("error_code", sa.String(length=48)))
    op.add_column(
        "chat_runs",
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "chat_runs",
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.execute("UPDATE chat_runs SET started_at = created_at, finished_at = created_at")
    op.alter_column("chat_runs", "started_at", nullable=False)
    op.alter_column("chat_runs", "result", nullable=True)
    op.create_check_constraint(
        "ck_chat_runs_status",
        "chat_runs",
        "status IN ('running', 'completed', 'failed', 'cancelled')",
    )
    op.create_check_constraint(
        "ck_chat_runs_terminal_state",
        "chat_runs",
        "(status = 'running' AND result IS NULL AND finished_at IS NULL) OR "
        "(status = 'completed' AND result IS NOT NULL AND finished_at IS NOT NULL) OR "
        "(status IN ('failed', 'cancelled') AND result IS NULL AND finished_at IS NOT NULL)",
    )


def downgrade() -> None:
    op.execute("DELETE FROM chat_runs WHERE status <> 'completed'")
    op.drop_constraint("ck_chat_runs_terminal_state", "chat_runs", type_="check")
    op.drop_constraint("ck_chat_runs_status", "chat_runs", type_="check")
    op.alter_column("chat_runs", "result", nullable=False)
    op.drop_column("chat_runs", "finished_at")
    op.drop_column("chat_runs", "started_at")
    op.drop_column("chat_runs", "error_code")
    op.drop_column("chat_runs", "status")

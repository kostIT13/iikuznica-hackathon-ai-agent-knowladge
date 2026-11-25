"""Store chat feedback and recoverable failures by session."""

import sqlalchemy as sa
from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("chat_runs", sa.Column("question", sa.Text))
    op.add_column("chat_runs", sa.Column("vote", sa.String(4)))
    op.create_check_constraint(
        "ck_chat_runs_vote", "chat_runs", "vote IN ('up', 'down')"
    )
    op.create_table(
        "chat_failures",
        sa.Column("owner", sa.String(64), primary_key=True),
        sa.Column("client_message_id", sa.Uuid, primary_key=True),
        sa.Column("question", sa.Text),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.clock_timestamp(),
        ),
    )


def downgrade() -> None:
    op.drop_table("chat_failures")
    op.drop_constraint("ck_chat_runs_vote", "chat_runs", type_="check")
    op.drop_column("chat_runs", "vote")
    op.drop_column("chat_runs", "question")

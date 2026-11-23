"""Record the fingerprint of imported originals."""

import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("document_versions", sa.Column("source_sha256", sa.String(64)))


def downgrade() -> None:
    op.drop_column("document_versions", "source_sha256")

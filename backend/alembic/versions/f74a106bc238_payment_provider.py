"""Preserve the actual provider on each payment."""
from alembic import op
import sqlalchemy as sa

revision = "f74a106bc238"
down_revision = "e63c905a127b"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("payments", sa.Column("rate_provider", sa.String(32), nullable=True))


def downgrade():
    op.drop_column("payments", "rate_provider")

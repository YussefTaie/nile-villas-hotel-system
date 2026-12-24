"""Store stale-rate confirmations with the invoice."""
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB
import sqlalchemy as sa

revision = "e63c905a127b"
down_revision = "d52a81b079e3"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("invoices", sa.Column("stale_rate_confirmations", JSONB(), nullable=True))


def downgrade():
    op.drop_column("invoices", "stale_rate_confirmations")

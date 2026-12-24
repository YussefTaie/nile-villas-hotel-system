"""Keep invoice-specific exchange-rate override reasons."""
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB
import sqlalchemy as sa

revision = "c47f260ad931"
down_revision = "b83e1a906d24"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("invoices", sa.Column("rate_overrides", JSONB(), nullable=True))


def downgrade():
    op.drop_column("invoices", "rate_overrides")

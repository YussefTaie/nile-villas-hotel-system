"""Rate provenance and currency pinning."""
from alembic import op
import sqlalchemy as sa

revision = "a31d09f48c62"
down_revision = "2b81a5c46d90"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("exchange_rates", sa.Column("rate_date", sa.Date(), nullable=True))
    op.add_column("exchange_rates", sa.Column("fetched_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("exchange_rates", sa.Column("provider", sa.String(32), nullable=True))
    op.add_column("exchange_rates", sa.Column("pinned", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.execute("UPDATE exchange_rates SET pinned = TRUE WHERE source = 'MANUAL'")


def downgrade():
    for name in ("pinned", "provider", "fetched_at", "rate_date"):
        op.drop_column("exchange_rates", name)

"""Record scheduled rate fetch attempts across application restarts."""
from alembic import op
import sqlalchemy as sa

revision = "b83e1a906d24"
down_revision = "a31d09f48c62"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("rate_fetch_attempts",
        sa.Column("banking_date", sa.Date(), primary_key=True),
        sa.Column("slot", sa.String(10), primary_key=True),
        sa.Column("status", sa.String(12), nullable=False),
        sa.Column("message", sa.Text(), nullable=True))


def downgrade():
    op.drop_table("rate_fetch_attempts")

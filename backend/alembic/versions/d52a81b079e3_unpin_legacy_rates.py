"""Remove automatic pins assigned to existing manual rates by the provenance migration."""
from alembic import op

revision = "d52a81b079e3"
down_revision = "c47f260ad931"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("UPDATE exchange_rates SET pinned = FALSE WHERE source = 'MANUAL' AND rate_date IS NULL")


def downgrade():
    # Explicit operator pins cannot be reconstructed.
    pass

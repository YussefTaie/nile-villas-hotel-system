"""Store creation keys independently for invoices and tips."""

from alembic import op
import sqlalchemy as sa

revision = "2b81a5c46d90"
down_revision = "9f41d6b30a72"
branch_labels = None
depends_on = None


def upgrade() -> None:
    for table in ("invoices", "tips"):
        op.add_column(table, sa.Column("idempotency_key", sa.String(128), nullable=True))
        op.create_unique_constraint(f"uq_{table}_idempotency_key", table, ["idempotency_key"])


def downgrade() -> None:
    for table in ("tips", "invoices"):
        op.drop_constraint(f"uq_{table}_idempotency_key", table, type_="unique")
        op.drop_column(table, "idempotency_key")

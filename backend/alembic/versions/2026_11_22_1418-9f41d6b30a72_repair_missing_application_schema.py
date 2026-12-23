"""Keep the repair revision in the migration chain.

Manual recovery SQL lives in backend/scripts/repair_missing_application_schema.sql.
"""

revision = "9f41d6b30a72"
down_revision = "46720e92d170"
branch_labels = None
depends_on = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass

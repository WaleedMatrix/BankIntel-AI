"""Enable the PostgreSQL vector extension."""

from alembic import op

revision: str = "0001_enable_vector"
down_revision: str | None = None
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")


def downgrade() -> None:
    """Preserve vector because the extension may predate this revision or be shared."""

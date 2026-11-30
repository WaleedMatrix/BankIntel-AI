"""Allow bounded reviewed PDF runs to retain original page identities."""

from alembic import op

revision = "0006_reviewed_pdf_ranges"
down_revision = "0005_lexical_retrieval"
branch_labels = None
depends_on = None


def _replace(run_check: str, page_check: str) -> None:
    op.drop_constraint("ck_run_pages", "extraction_runs", type_="check")
    op.create_check_constraint("ck_run_pages", "extraction_runs", run_check)
    op.drop_constraint("ck_page_number", "extraction_pages", type_="check")
    op.create_check_constraint("ck_page_number", "extraction_pages", page_check)


def upgrade() -> None:
    _replace(
        "page_count IS NULL OR page_count BETWEEN 1 AND CASE WHEN "
        "config->>'native_profile' = 'reviewed-native-ranges-v1' THEN 240 ELSE 100 END",
        "page_number BETWEEN 1 AND 240",
    )


def downgrade() -> None:
    _replace("page_count IS NULL OR page_count BETWEEN 1 AND 100", "page_number BETWEEN 1 AND 100")

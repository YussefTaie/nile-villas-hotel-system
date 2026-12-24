from sqlalchemy import text


async def test_migrated_schema_contains_database_objects(db_session):
    revision = await db_session.scalar(text("SELECT version_num FROM alembic_version"))
    assert revision == "e63c905a127b"
    columns = set((await db_session.execute(text("""
        SELECT column_name FROM information_schema.columns
        WHERE table_schema = 'public' AND table_name = 'exchange_rates'
    """))).scalars())
    assert {"rate_date", "fetched_at", "provider", "pinned"} <= columns
    functions = set((await db_session.execute(text("""
        SELECT p.proname FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace
        WHERE n.nspname = 'public'
    """))).scalars())
    assert {"generate_invoice_number", "set_updated_at_column", "prevent_invoice_hard_delete"} <= functions
    triggers = set((await db_session.execute(text("""
        SELECT tgname FROM pg_trigger WHERE NOT tgisinternal
    """))).scalars())
    assert {"trg_categories_updated_at", "trg_products_updated_at", "trg_invoices_updated_at",
            "trg_invoices_prevent_hard_delete"} <= triggers
    assert await db_session.scalar(text("""
        SELECT count(*) FROM pg_sequences WHERE schemaname = 'public' AND sequencename = 'invoice_number_seq'
    """)) == 1

-- Manual recovery only. Back up and inspect the database first.
-- For a database at 46720e92d170 with all application tables missing.
-- This script does not change the Alembic revision. Run with psql -v ON_ERROR_STOP=1.
BEGIN;
DO $check$
BEGIN
    IF current_schema() <> 'public'
       OR (SELECT array_agg(version_num::text ORDER BY version_num) FROM public.alembic_version)
          IS DISTINCT FROM ARRAY['46720e92d170']::text[]
       OR EXISTS (SELECT 1 FROM pg_tables WHERE schemaname = 'public' AND tablename <> 'alembic_version')
    THEN
        RAISE EXCEPTION 'Unexpected schema or revision; inspect before repairing';
    END IF;
END
$check$;
CREATE SEQUENCE IF NOT EXISTS invoice_number_seq START WITH 1 INCREMENT BY 1 NO CYCLE;

CREATE OR REPLACE FUNCTION generate_invoice_number()
    RETURNS varchar(32)
    LANGUAGE plpgsql
    AS $$
    DECLARE
        sequence_value bigint;
    BEGIN
        sequence_value := nextval('invoice_number_seq'::regclass);
        IF sequence_value < 1000000 THEN
            RETURN 'INV-' || lpad(sequence_value::text, 6, '0');
        END IF;
        RETURN 'INV-' || sequence_value::text;
    END;
    $$;;

CREATE OR REPLACE FUNCTION set_updated_at_column()
    RETURNS trigger
    LANGUAGE plpgsql
    AS $$
    BEGIN
        NEW.updated_at := clock_timestamp();
        RETURN NEW;
    END;
    $$;;

CREATE OR REPLACE FUNCTION prevent_invoice_hard_delete()
    RETURNS trigger
    LANGUAGE plpgsql
    AS $$
    BEGIN
        RAISE EXCEPTION 'Invoices cannot be deleted';
    END;
    $$;;

CREATE TABLE categories (
    id INTEGER GENERATED ALWAYS AS IDENTITY, 
    name VARCHAR(50) NOT NULL, 
    description VARCHAR(255), 
    is_active BOOLEAN DEFAULT TRUE NOT NULL, 
    display_order INTEGER DEFAULT 0 NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT clock_timestamp() NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT clock_timestamp() NOT NULL, 
    PRIMARY KEY (id), 
    CONSTRAINT ck_categories_name_nonempty CHECK (length(trim(name)) > 0), 
    CONSTRAINT uq_categories_name UNIQUE (name)
);

CREATE TABLE exchange_rates (
    id INTEGER GENERATED ALWAYS AS IDENTITY, 
    currency VARCHAR(3) NOT NULL, 
    rate_to_usd NUMERIC(18, 6) NOT NULL, 
    source VARCHAR(20) DEFAULT 'MANUAL' NOT NULL, 
    is_current BOOLEAN DEFAULT TRUE NOT NULL, 
    effective_from TIMESTAMP WITH TIME ZONE DEFAULT clock_timestamp() NOT NULL, 
    effective_to TIMESTAMP WITH TIME ZONE, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT clock_timestamp() NOT NULL, 
    PRIMARY KEY (id), 
    CONSTRAINT ck_exchange_rates_currency CHECK (currency IN ('EUR', 'EGP')), 
    CONSTRAINT ck_exchange_rates_source CHECK (source IN ('MANUAL', 'CENTRAL_BANK')), 
    CONSTRAINT ck_exchange_rates_current_consistency CHECK ((is_current = TRUE AND effective_to IS NULL) OR (is_current = FALSE AND effective_to IS NOT NULL)), 
    CONSTRAINT ck_exchange_rates_interval CHECK (effective_to IS NULL OR effective_from < effective_to), 
    CONSTRAINT ck_exchange_rates_rate_positive CHECK (rate_to_usd > 0)
);

CREATE UNIQUE INDEX uq_exchange_rates_current_currency ON exchange_rates (currency) WHERE is_current = TRUE;

CREATE TABLE invoices (
    id BIGINT GENERATED ALWAYS AS IDENTITY, 
    invoice_number VARCHAR(32) DEFAULT generate_invoice_number() NOT NULL, 
    status VARCHAR(20) DEFAULT 'OPEN' NOT NULL, 
    total_amount_usd NUMERIC(12, 2) DEFAULT 0.00 NOT NULL, 
    completed_at TIMESTAMP WITH TIME ZONE, 
    cancelled_at TIMESTAMP WITH TIME ZONE, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT clock_timestamp() NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT clock_timestamp() NOT NULL, 
    PRIMARY KEY (id), 
    CONSTRAINT ck_invoices_cancelled_consistency CHECK ((status = 'CANCELLED' AND cancelled_at IS NOT NULL) OR (status <> 'CANCELLED' AND cancelled_at IS NULL)), 
    CONSTRAINT ck_invoices_paid_consistency CHECK ((status = 'PAID' AND completed_at IS NOT NULL AND total_amount_usd > 0) OR (status <> 'PAID' AND completed_at IS NULL)), 
    CONSTRAINT ck_invoices_status CHECK (status IN ('OPEN', 'PAID', 'CANCELLED')), 
    CONSTRAINT ck_invoices_total_nonnegative CHECK (total_amount_usd >= 0), 
    CONSTRAINT uq_invoices_invoice_number UNIQUE (invoice_number)
);

CREATE INDEX ix_invoices_paid_completed_at ON invoices (completed_at DESC) WHERE status = 'PAID';

CREATE INDEX ix_invoices_status_created_at ON invoices (status, created_at DESC);

CREATE TABLE payments (
    id BIGINT GENERATED ALWAYS AS IDENTITY, 
    invoice_id BIGINT NOT NULL, 
    currency VARCHAR(3) NOT NULL, 
    amount_applied NUMERIC(12, 2) NOT NULL, 
    exchange_rate NUMERIC(18, 6) NOT NULL, 
    amount_usd_equivalent NUMERIC(12, 2) NOT NULL, 
    rate_source VARCHAR(20) NOT NULL, 
    payment_method VARCHAR(10) NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT clock_timestamp() NOT NULL, 
    PRIMARY KEY (id), 
    CONSTRAINT ck_payments_currency_rate_source CHECK ((currency = 'USD' AND exchange_rate = 1.000000 AND rate_source = 'BASE') OR (currency <> 'USD' AND rate_source IN ('MANUAL', 'CENTRAL_BANK'))), 
    CONSTRAINT ck_payments_currency CHECK (currency IN ('USD', 'EUR', 'EGP')), 
    CONSTRAINT ck_payments_method CHECK (payment_method IN ('CASH', 'VISA')), 
    CONSTRAINT ck_payments_rate_source CHECK (rate_source IN ('MANUAL', 'CENTRAL_BANK', 'BASE')), 
    CONSTRAINT ck_payments_amount_positive CHECK (amount_applied > 0), 
    CONSTRAINT ck_payments_usd_equivalent_positive CHECK (amount_usd_equivalent > 0), 
    CONSTRAINT ck_payments_exchange_rate_positive CHECK (exchange_rate > 0), 
    FOREIGN KEY(invoice_id) REFERENCES invoices (id) ON DELETE RESTRICT
);

CREATE INDEX ix_payments_created_at ON payments (created_at DESC);

CREATE INDEX ix_payments_invoice_id ON payments (invoice_id);

CREATE TABLE products (
    id INTEGER GENERATED ALWAYS AS IDENTITY, 
    category_id INTEGER NOT NULL, 
    name VARCHAR(100) NOT NULL, 
    description VARCHAR(255), 
    unit_price_usd NUMERIC(10, 2) NOT NULL, 
    is_available BOOLEAN DEFAULT TRUE NOT NULL, 
    is_active BOOLEAN DEFAULT TRUE NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT clock_timestamp() NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT clock_timestamp() NOT NULL, 
    PRIMARY KEY (id), 
    CONSTRAINT ck_products_name_nonempty CHECK (length(trim(name)) > 0), 
    CONSTRAINT ck_products_unit_price_nonnegative CHECK (unit_price_usd >= 0), 
    FOREIGN KEY(category_id) REFERENCES categories (id) ON DELETE RESTRICT
);

CREATE INDEX ix_products_category_active_available ON products (category_id, is_active, is_available);

CREATE TABLE tips (
    id BIGINT GENERATED ALWAYS AS IDENTITY, 
    invoice_id BIGINT, 
    currency VARCHAR(3) NOT NULL, 
    amount_received NUMERIC(12, 2) NOT NULL, 
    exchange_rate NUMERIC(18, 6) NOT NULL, 
    amount_usd_equivalent NUMERIC(12, 2) NOT NULL, 
    rate_source VARCHAR(20) NOT NULL, 
    payment_method VARCHAR(10) NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT clock_timestamp() NOT NULL, 
    PRIMARY KEY (id), 
    CONSTRAINT ck_tips_currency_rate_source CHECK ((currency = 'USD' AND exchange_rate = 1.000000 AND rate_source = 'BASE') OR (currency <> 'USD' AND rate_source IN ('MANUAL', 'CENTRAL_BANK'))), 
    CONSTRAINT ck_tips_currency CHECK (currency IN ('USD', 'EUR', 'EGP')), 
    CONSTRAINT ck_tips_method CHECK (payment_method IN ('CASH', 'VISA')), 
    CONSTRAINT ck_tips_rate_source CHECK (rate_source IN ('MANUAL', 'CENTRAL_BANK', 'BASE')), 
    CONSTRAINT ck_tips_amount_positive CHECK (amount_received > 0), 
    CONSTRAINT ck_tips_usd_equivalent_positive CHECK (amount_usd_equivalent > 0), 
    CONSTRAINT ck_tips_exchange_rate_positive CHECK (exchange_rate > 0), 
    FOREIGN KEY(invoice_id) REFERENCES invoices (id) ON DELETE RESTRICT
);

CREATE INDEX ix_tips_created_at ON tips (created_at DESC);

CREATE INDEX ix_tips_invoice_id ON tips (invoice_id) WHERE invoice_id IS NOT NULL;

CREATE TABLE invoice_items (
    id BIGINT GENERATED ALWAYS AS IDENTITY, 
    invoice_id BIGINT NOT NULL, 
    product_id INTEGER, 
    product_name_snapshot VARCHAR(100) NOT NULL, 
    category_name_snapshot VARCHAR(50) NOT NULL, 
    unit_price_usd NUMERIC(10, 2) NOT NULL, 
    quantity INTEGER DEFAULT 1 NOT NULL, 
    line_total_usd NUMERIC(12, 2) NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT clock_timestamp() NOT NULL, 
    PRIMARY KEY (id), 
    CONSTRAINT ck_invoice_items_line_total CHECK (line_total_usd = quantity * unit_price_usd), 
    CONSTRAINT ck_invoice_items_quantity_positive CHECK (quantity > 0), 
    CONSTRAINT ck_invoice_items_unit_price_nonnegative CHECK (unit_price_usd >= 0), 
    FOREIGN KEY(invoice_id) REFERENCES invoices (id) ON DELETE RESTRICT, 
    FOREIGN KEY(product_id) REFERENCES products (id) ON DELETE SET NULL
);

CREATE INDEX ix_invoice_items_invoice_id ON invoice_items (invoice_id);

CREATE INDEX ix_invoice_items_product_id ON invoice_items (product_id);

CREATE INDEX ix_invoice_items_product_name_snapshot ON invoice_items (product_name_snapshot);

CREATE TRIGGER trg_categories_updated_at
    BEFORE UPDATE ON categories
    FOR EACH ROW EXECUTE FUNCTION set_updated_at_column();

CREATE TRIGGER trg_products_updated_at
    BEFORE UPDATE ON products
    FOR EACH ROW EXECUTE FUNCTION set_updated_at_column();

CREATE TRIGGER trg_invoices_updated_at
    BEFORE UPDATE ON invoices
    FOR EACH ROW EXECUTE FUNCTION set_updated_at_column();

CREATE TRIGGER trg_invoices_prevent_hard_delete
    BEFORE DELETE ON invoices
    FOR EACH ROW EXECUTE FUNCTION prevent_invoice_hard_delete();


COMMIT;

PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS accounts (
    id   INTEGER PRIMARY KEY AUTOINCREMENT,
    iban TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    bic  TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS counterparties (
    id   INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    iban TEXT
);

DROP INDEX IF EXISTS idx_counterparties_iban;

CREATE UNIQUE INDEX IF NOT EXISTS idx_counterparties_name_iban
    ON counterparties(LOWER(name), COALESCE(iban, ''));

CREATE INDEX IF NOT EXISTS idx_counterparties_iban_lookup
    ON counterparties(iban)
    WHERE iban IS NOT NULL;

CREATE TABLE IF NOT EXISTS categories (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    name      TEXT NOT NULL,
    parent_id INTEGER REFERENCES categories(id) ON DELETE RESTRICT,
    color     TEXT NOT NULL DEFAULT '#64748b'
);

CREATE UNIQUE INDEX IF NOT EXISTS idx_categories_root_name
    ON categories(LOWER(name))
    WHERE parent_id IS NULL;

CREATE UNIQUE INDEX IF NOT EXISTS idx_categories_sub_name
    ON categories(parent_id, LOWER(name))
    WHERE parent_id IS NOT NULL;

CREATE TABLE IF NOT EXISTS statement_imports (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    bank_name     TEXT NOT NULL,
    filename      TEXT NOT NULL,
    imported_at   TEXT NOT NULL,
    rows_imported INTEGER NOT NULL,
    rows_skipped  INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS transactions (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    external_id     TEXT NOT NULL UNIQUE,
    account_id      INTEGER NOT NULL REFERENCES accounts(id) ON DELETE RESTRICT,
    counterparty_id INTEGER REFERENCES counterparties(id) ON DELETE SET NULL,
    import_id       INTEGER REFERENCES statement_imports(id) ON DELETE SET NULL,
    booking_date    TEXT NOT NULL,
    amount_cents    INTEGER NOT NULL,
    currency        TEXT NOT NULL DEFAULT 'EUR',
    description     TEXT NOT NULL DEFAULT '',
    category_id     INTEGER REFERENCES categories(id) ON DELETE SET NULL,
    subcategory_id  INTEGER REFERENCES categories(id) ON DELETE SET NULL,
    is_transfer     INTEGER NOT NULL DEFAULT 0 CHECK (is_transfer IN (0, 1)),
    raw_metadata    TEXT NOT NULL DEFAULT '{}'
);

CREATE INDEX IF NOT EXISTS idx_transactions_booking_date
    ON transactions(booking_date);

CREATE INDEX IF NOT EXISTS idx_transactions_category
    ON transactions(category_id);

CREATE INDEX IF NOT EXISTS idx_transactions_subcategory
    ON transactions(subcategory_id);

CREATE INDEX IF NOT EXISTS idx_transactions_account
    ON transactions(account_id);

CREATE INDEX IF NOT EXISTS idx_transactions_counterparty
    ON transactions(counterparty_id);

CREATE INDEX IF NOT EXISTS idx_transactions_transfer
    ON transactions(is_transfer);

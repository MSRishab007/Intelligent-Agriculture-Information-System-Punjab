-- AgriAgent Punjab: unified store schema (db/punjab_agri.db).
-- Single source of truth. agents/unified_store.py executes this file; the document and web
-- agents create the same tables. Load a dump with:  sqlite3 new.db < db/dump/punjab_agri_dump.sql

PRAGMA foreign_keys = ON;

-- Reference table: Local Government Directory (LGD) codes for Punjab and its 23 districts.
CREATE TABLE IF NOT EXISTS lgd_locations (
    lgd_code       INTEGER PRIMARY KEY,
    canonical_name TEXT NOT NULL UNIQUE,
    admin_level    TEXT NOT NULL CHECK (admin_level IN ('STATE', 'DISTRICT'))
);

-- One row per extracted fact. Every row is traceable to its source through source_locator.
CREATE TABLE IF NOT EXISTS extracted_records (
    record_id          INTEGER PRIMARY KEY AUTOINCREMENT,
    source             TEXT NOT NULL,                       -- source name, e.g. PAU_PoP_Rabi_2025_26
    source_type        TEXT NOT NULL CHECK (source_type IN ('Database', 'Document', 'Web', 'OCR_Document')),
    agent              TEXT NOT NULL,                       -- agent that produced the row
    run_id             TEXT NOT NULL,                       -- pipeline run that produced the row
    source_locator     TEXT NOT NULL,                       -- page / table / row / URL / record id
    crop               TEXT NOT NULL,                       -- canonical crop, or ALL_CROPS
    variety_or_context TEXT,
    location_lgd       INTEGER NOT NULL REFERENCES lgd_locations(lgd_code),
    location_name      TEXT NOT NULL,
    period             TEXT NOT NULL,                       -- YYYY, YYYY-YY or YYYY-MM-DD
    variable           TEXT NOT NULL,
    raw_value          TEXT,                                -- value exactly as printed in the source
    raw_unit           TEXT,
    value              REAL,                                -- value in the canonical unit; NULL only if is_missing = 1
    unit               TEXT NOT NULL CHECK (unit IN (
                           'kg/ha', 'ha', 'tonnes', 'INR/100kg', 'kg/acre', 'pH', 'g/kg',
                           'celsius', 'mm', 'percent', 'm', 'MISSING')),
    is_missing         INTEGER NOT NULL DEFAULT 0 CHECK (is_missing IN (0, 1)),
    UNIQUE (source, source_locator, crop, location_lgd, period, variable)
);

-- Text passages for retrieval, with the same provenance columns.
CREATE TABLE IF NOT EXISTS rag_chunks (
    chunk_id          INTEGER PRIMARY KEY AUTOINCREMENT,
    source            TEXT NOT NULL,
    agent             TEXT NOT NULL,
    run_id            TEXT NOT NULL,
    source_locator    TEXT NOT NULL,
    crop              TEXT NOT NULL,
    language_original TEXT NOT NULL,
    text_original     TEXT NOT NULL,
    text_english      TEXT NOT NULL,
    UNIQUE (source, source_locator)
);

CREATE INDEX IF NOT EXISTS idx_records_lookup ON extracted_records (crop, location_lgd, period, variable);
CREATE INDEX IF NOT EXISTS idx_records_source ON extracted_records (source_type, agent);

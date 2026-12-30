-- =============================================================================
-- MythosExplorer — Relational SQLite Schema (3 Tables with Foreign Keys)
-- =============================================================================
PRAGMA foreign_keys = ON;

DROP TABLE IF EXISTS myths;
DROP TABLE IF EXISTS deities;
DROP TABLE IF EXISTS civilizations;

-- 1. Civilizations
CREATE TABLE civilizations (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    name            TEXT NOT NULL UNIQUE,
    region          TEXT NOT NULL,
    era             TEXT NOT NULL,
    primary_source  TEXT NOT NULL,
    description     TEXT NOT NULL
);

-- 2. Deities (linked to civilizations, with optional self-referencing parent)
CREATE TABLE deities (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    name             TEXT NOT NULL UNIQUE,
    civilization_id  INTEGER NOT NULL,
    domain           TEXT NOT NULL,
    role             TEXT NOT NULL,
    symbol           TEXT,
    parent_deity_id  INTEGER,
    alignment_note   TEXT,
    FOREIGN KEY (civilization_id) REFERENCES civilizations(id) ON DELETE CASCADE,
    FOREIGN KEY (parent_deity_id) REFERENCES deities(id) ON DELETE SET NULL
);

-- 3. Myths & Legends (linked to civilizations and primary deity)
CREATE TABLE myths (
    id                INTEGER PRIMARY KEY AUTOINCREMENT,
    title             TEXT NOT NULL UNIQUE,
    civilization_id   INTEGER NOT NULL,
    primary_deity_id  INTEGER,
    theme             TEXT NOT NULL,
    estimated_period  TEXT,
    summary           TEXT NOT NULL,
    primary_source    TEXT NOT NULL,
    FOREIGN KEY (civilization_id) REFERENCES civilizations(id) ON DELETE CASCADE,
    FOREIGN KEY (primary_deity_id) REFERENCES deities(id) ON DELETE SET NULL
);

-- Helpful indexes for joins & filters
CREATE INDEX IF NOT EXISTS idx_deities_civilization ON deities(civilization_id);
CREATE INDEX IF NOT EXISTS idx_deities_parent ON deities(parent_deity_id);
CREATE INDEX IF NOT EXISTS idx_myths_civilization ON myths(civilization_id);
CREATE INDEX IF NOT EXISTS idx_myths_deity ON myths(primary_deity_id);
CREATE INDEX IF NOT EXISTS idx_myths_theme ON myths(theme);

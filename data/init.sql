-- ═══════════════════════════════════════════════════════════════
--  Jumpchain / CYOA Platform — SQLite Schema v1.0
-- ═══════════════════════════════════════════════════════════════
PRAGMA journal_mode = WAL;
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS users (
    id            TEXT PRIMARY KEY DEFAULT (lower(hex(randomblob(16)))),
    username      TEXT UNIQUE NOT NULL,
    display_name  TEXT NOT NULL,
    avatar_path   TEXT,
    settings_json TEXT DEFAULT '{}',
    created_at    DATETIME DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS documents (
    id            TEXT PRIMARY KEY DEFAULT (lower(hex(randomblob(16)))),
    name          TEXT NOT NULL,
    description   TEXT,
    filepath      TEXT NOT NULL,
    thumbnail_path TEXT,
    doc_type      TEXT NOT NULL DEFAULT 'jumpchain',
    parsed_at     DATETIME,
    parser_used   TEXT,
    status        TEXT NOT NULL DEFAULT 'pending',
    error_msg     TEXT,
    created_at    DATETIME DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS parsing_jobs (
    id            TEXT PRIMARY KEY DEFAULT (lower(hex(randomblob(16)))),
    doc_id        TEXT NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    status        TEXT NOT NULL DEFAULT 'queued',
    parser_used   TEXT,
    progress_pct  REAL DEFAULT 0,
    started_at    DATETIME,
    completed_at  DATETIME,
    error_msg     TEXT
);

CREATE TABLE IF NOT EXISTS characters (
    id            TEXT PRIMARY KEY DEFAULT (lower(hex(randomblob(16)))),
    user_id       TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    name          TEXT NOT NULL,
    description   TEXT,
    avatar_path   TEXT,
    notes         TEXT,
    created_at    DATETIME DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS jumpchains (
    id            TEXT PRIMARY KEY DEFAULT (lower(hex(randomblob(16)))),
    character_id  TEXT NOT NULL REFERENCES characters(id) ON DELETE CASCADE,
    name          TEXT NOT NULL,
    description   TEXT,
    created_at    DATETIME DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS jumpchain_jumps (
    id              TEXT PRIMARY KEY DEFAULT (lower(hex(randomblob(16)))),
    jumpchain_id    TEXT NOT NULL REFERENCES jumpchains(id) ON DELETE CASCADE,
    doc_id          TEXT NOT NULL REFERENCES documents(id),
    sequence_number INTEGER NOT NULL,
    label           TEXT,
    notes           TEXT,
    UNIQUE(jumpchain_id, sequence_number)
);

CREATE TABLE IF NOT EXISTS jump_sessions (
    id                TEXT PRIMARY KEY DEFAULT (lower(hex(randomblob(16)))),
    character_id      TEXT NOT NULL REFERENCES characters(id) ON DELETE CASCADE,
    doc_id            TEXT NOT NULL REFERENCES documents(id),
    jumpchain_jump_id TEXT REFERENCES jumpchain_jumps(id),
    status            TEXT NOT NULL DEFAULT 'in_progress',
    started_at        DATETIME DEFAULT CURRENT_TIMESTAMP,
    completed_at      DATETIME,
    stipend_credit_json TEXT
);

CREATE TABLE IF NOT EXISTS selections (
    id               TEXT PRIMARY KEY DEFAULT (lower(hex(randomblob(16)))),
    session_id       TEXT NOT NULL REFERENCES jump_sessions(id) ON DELETE CASCADE,
    option_id        TEXT NOT NULL,
    quantity         INTEGER NOT NULL DEFAULT 1,
    discount_applied REAL DEFAULT 0,
    currency_used    TEXT,
    cost_paid        REAL DEFAULT 0,
    notes            TEXT,
    selected_at      DATETIME DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS currencies (
    id            TEXT PRIMARY KEY DEFAULT (lower(hex(randomblob(16)))),
    character_id  TEXT NOT NULL REFERENCES characters(id) ON DELETE CASCADE,
    currency_name TEXT NOT NULL,
    total_amount  REAL NOT NULL DEFAULT 0,
    spent_amount  REAL NOT NULL DEFAULT 0,
    updated_at    DATETIME DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(character_id, currency_name)
);

CREATE TABLE IF NOT EXISTS currency_grants (
    id            TEXT PRIMARY KEY DEFAULT (lower(hex(randomblob(16)))),
    session_id    TEXT NOT NULL REFERENCES jump_sessions(id) ON DELETE CASCADE,
    currency_name TEXT NOT NULL,
    amount        REAL NOT NULL,
    source_label  TEXT,
    granted_at    DATETIME DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS items (
    id              TEXT PRIMARY KEY DEFAULT (lower(hex(randomblob(16)))),
    character_id    TEXT NOT NULL REFERENCES characters(id) ON DELETE CASCADE,
    name            TEXT NOT NULL,
    description     TEXT,
    source_doc_id   TEXT REFERENCES documents(id),
    source_option_id TEXT,
    quantity        INTEGER NOT NULL DEFAULT 1,
    acquired_at     DATETIME DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS embedding_jobs (
    id            TEXT PRIMARY KEY DEFAULT (lower(hex(randomblob(16)))),
    doc_id        TEXT NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    status        TEXT NOT NULL DEFAULT 'queued',
    llm_plugin    TEXT,
    started_at    DATETIME,
    completed_at  DATETIME,
    error_msg     TEXT
);

CREATE TABLE IF NOT EXISTS ai_sessions (
    id            TEXT PRIMARY KEY DEFAULT (lower(hex(randomblob(16)))),
    character_id  TEXT REFERENCES characters(id) ON DELETE SET NULL,
    prompt        TEXT NOT NULL,
    response      TEXT,
    docs_used     TEXT DEFAULT '[]',
    llm_plugin    TEXT,
    run_json      TEXT,
    created_at    DATETIME DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_parsing_jobs_doc    ON parsing_jobs(doc_id);
CREATE INDEX IF NOT EXISTS idx_characters_user     ON characters(user_id);
CREATE INDEX IF NOT EXISTS idx_jumpchains_char     ON jumpchains(character_id);
CREATE INDEX IF NOT EXISTS idx_jc_jumps_chain      ON jumpchain_jumps(jumpchain_id);
CREATE INDEX IF NOT EXISTS idx_sessions_char       ON jump_sessions(character_id);
CREATE INDEX IF NOT EXISTS idx_sessions_doc        ON jump_sessions(doc_id);
CREATE INDEX IF NOT EXISTS idx_selections_session  ON selections(session_id);
CREATE INDEX IF NOT EXISTS idx_currencies_char     ON currencies(character_id);
CREATE INDEX IF NOT EXISTS idx_items_char          ON items(character_id);
CREATE INDEX IF NOT EXISTS idx_ai_sessions_char    ON ai_sessions(character_id);

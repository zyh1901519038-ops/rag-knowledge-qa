-- Frozen SQLite WAL schema for B2 Hybrid RAG Workbench (Phase 0)
-- Connection setup in storage/db.py should enable:
--   PRAGMA journal_mode = WAL;
--   PRAGMA synchronous = NORMAL;
--   PRAGMA foreign_keys = ON;

PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS documents (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    file_type TEXT NOT NULL,
    size_bytes INTEGER NOT NULL DEFAULT 0,
    chunk_count INTEGER NOT NULL DEFAULT 0,
    is_preset INTEGER NOT NULL DEFAULT 0 CHECK (is_preset IN (0, 1)),
    chunk_size INTEGER NOT NULL DEFAULT 450,
    chunk_overlap INTEGER NOT NULL DEFAULT 80,
    embed_model TEXT NOT NULL DEFAULT 'local_proj_384',
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_documents_preset_created
    ON documents (is_preset, created_at DESC);

CREATE INDEX IF NOT EXISTS idx_documents_name
    ON documents (name);

CREATE TABLE IF NOT EXISTS chunks (
    id TEXT PRIMARY KEY,
    doc_id TEXT NOT NULL,
    doc_name TEXT NOT NULL,
    chunk_index INTEGER NOT NULL,
    heading_path TEXT NOT NULL DEFAULT '',
    page_no INTEGER,
    line_start INTEGER,
    line_end INTEGER,
    char_start INTEGER NOT NULL DEFAULT 0,
    char_end INTEGER NOT NULL DEFAULT 0,
    overlap_prefix_len INTEGER NOT NULL DEFAULT 0,
    text TEXT NOT NULL,
    embed_model TEXT NOT NULL DEFAULT 'local_proj_384',
    vector_dim INTEGER NOT NULL DEFAULT 0,
    vector_blob BLOB,
    FOREIGN KEY (doc_id) REFERENCES documents (id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_chunks_doc_order
    ON chunks (doc_id, chunk_index);

CREATE INDEX IF NOT EXISTS idx_chunks_embed_model
    ON chunks (embed_model);

CREATE TABLE IF NOT EXISTS messages (
    id TEXT PRIMARY KEY,
    session_id TEXT NOT NULL,
    role TEXT NOT NULL CHECK (role IN ('user', 'assistant')),
    content TEXT NOT NULL,
    citations_json TEXT NOT NULL DEFAULT '[]',
    trace_json TEXT,
    refused INTEGER NOT NULL DEFAULT 0 CHECK (refused IN (0, 1)),
    model_used TEXT NOT NULL DEFAULT 'offline',
    ttft_ms REAL,
    total_ms REAL,
    token_usage_json TEXT,
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_messages_session_created
    ON messages (session_id, created_at ASC);

CREATE TABLE IF NOT EXISTS eval_runs (
    run_id TEXT PRIMARY KEY,
    run_name TEXT NOT NULL,
    created_at TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'completed' CHECK (status IN ('completed', 'failed')),
    dataset_size INTEGER NOT NULL DEFAULT 0,
    modes_json TEXT NOT NULL DEFAULT '[]',
    embed_model TEXT NOT NULL DEFAULT 'local_proj_384',
    reranker_model TEXT NOT NULL DEFAULT 'heuristic_cross',
    duration_ms REAL NOT NULL DEFAULT 0.0,
    metrics_json TEXT NOT NULL DEFAULT '[]'
);

CREATE INDEX IF NOT EXISTS idx_eval_runs_created
    ON eval_runs (created_at DESC);

CREATE TABLE IF NOT EXISTS eval_case_results (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id TEXT NOT NULL,
    case_id TEXT NOT NULL,
    category TEXT NOT NULL,
    mode TEXT NOT NULL,
    question TEXT NOT NULL,
    should_refuse INTEGER NOT NULL DEFAULT 0 CHECK (should_refuse IN (0, 1)),
    actual_refused INTEGER NOT NULL DEFAULT 0 CHECK (actual_refused IN (0, 1)),
    refusal_correct INTEGER NOT NULL DEFAULT 0 CHECK (refusal_correct IN (0, 1)),
    recall_at_3 REAL NOT NULL DEFAULT 0.0,
    recall_at_5 REAL NOT NULL DEFAULT 0.0,
    mrr REAL NOT NULL DEFAULT 0.0,
    citation_faithfulness REAL NOT NULL DEFAULT 0.0,
    latency_ms REAL NOT NULL DEFAULT 0.0,
    top_chunk_ids_json TEXT NOT NULL DEFAULT '[]',
    top_doc_names_json TEXT NOT NULL DEFAULT '[]',
    matched_keywords_json TEXT NOT NULL DEFAULT '[]',
    answer_preview TEXT NOT NULL DEFAULT '',
    is_bad_case INTEGER NOT NULL DEFAULT 0 CHECK (is_bad_case IN (0, 1)),
    failure_reason TEXT,
    FOREIGN KEY (run_id) REFERENCES eval_runs (run_id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_eval_case_results_run_mode
    ON eval_case_results (run_id, mode);

CREATE INDEX IF NOT EXISTS idx_eval_case_results_run_case
    ON eval_case_results (run_id, case_id);

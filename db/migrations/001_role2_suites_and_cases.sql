-- Role 2 migration: test suites and benchmark cases.
-- Naming follows db/migrations/README.md (002 is reserved for Role 1's runs & answers).
-- Idempotent so scripts/seed_db.py can be re-run safely.
-- Ground-truth fields (such as relevant_doc_ids) live only in cases and are
-- never sent to the LLM prompt or the verifier.

CREATE TABLE IF NOT EXISTS suites (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS cases (
    id TEXT PRIMARY KEY,
    suite_id TEXT NOT NULL REFERENCES suites(id) ON DELETE CASCADE,
    qid TEXT NOT NULL,
    language TEXT NOT NULL,
    category TEXT NOT NULL,
    question TEXT NOT NULL,
    expected_behavior TEXT NOT NULL,
    relevant_doc_ids JSONB NOT NULL DEFAULT '[]'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    -- Prevent duplicate question IDs inside the same suite when re-importing.
    UNIQUE (suite_id, qid)
);

-- Speed up the Diagnose screen's failure-type x language matrix filters.
CREATE INDEX IF NOT EXISTS idx_cases_suite_id ON cases(suite_id);
CREATE INDEX IF NOT EXISTS idx_cases_language ON cases(language);
CREATE INDEX IF NOT EXISTS idx_cases_category ON cases(category);

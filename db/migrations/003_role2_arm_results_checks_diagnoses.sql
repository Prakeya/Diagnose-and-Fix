-- Role 2 migration: precomputed arm results, verifier checks, diagnoses, and fix_map.
-- Runs after 002_role1_runs_and_answers.sql once Role 1 adds it.
-- Idempotent so scripts/seed_db.py can be re-run safely.

CREATE TABLE IF NOT EXISTS arm_results (
    id BIGSERIAL PRIMARY KEY,
    -- Intentionally no REFERENCES runs(id) FK yet because Role 1's 002 migration
    -- has not landed; omitting it lets scripts/seed_db.py apply Role 2's schema now.
    run_id TEXT NOT NULL,
    case_id TEXT NOT NULL REFERENCES cases(id) ON DELETE CASCADE,
    arm TEXT NOT NULL CHECK (arm IN ('A', 'B', 'C', 'D')),
    -- Stores the effective answer for this arm (raw for A, gated for B/C, repaired for D).
    answer TEXT NOT NULL DEFAULT '',
    abstained BOOLEAN NOT NULL DEFAULT FALSE,
    citations JSONB NOT NULL DEFAULT '[]'::jsonb,
    retrieved_doc_ids JSONB NOT NULL DEFAULT '[]'::jsonb,
    correct BOOLEAN,
    -- Matches docs/api_contract.md source value for precomputed evaluation artifacts.
    source TEXT NOT NULL DEFAULT 'evaluation_artifact',
    UNIQUE (run_id, case_id, arm)
);

CREATE INDEX IF NOT EXISTS idx_arm_results_run_id ON arm_results(run_id);
CREATE INDEX IF NOT EXISTS idx_arm_results_case_id ON arm_results(case_id);
CREATE INDEX IF NOT EXISTS idx_arm_results_arm ON arm_results(arm);

CREATE TABLE IF NOT EXISTS checks (
    id BIGSERIAL PRIMARY KEY,
    arm_result_id BIGINT NOT NULL REFERENCES arm_results(id) ON DELETE CASCADE,
    verifier TEXT NOT NULL CHECK (verifier IN ('support_only', 'context_aware')),
    -- Raw internal verifier actions from docs/verifier_repair_contract.md.
    action TEXT NOT NULL CHECK (action IN ('accept', 'review', 'flag_support', 'flag_scope')),
    reason TEXT NOT NULL DEFAULT '',
    UNIQUE (arm_result_id, verifier)
);

CREATE INDEX IF NOT EXISTS idx_checks_arm_result_id ON checks(arm_result_id);

CREATE TABLE IF NOT EXISTS diagnoses (
    id BIGSERIAL PRIMARY KEY,
    case_id TEXT NOT NULL UNIQUE REFERENCES cases(id) ON DELETE CASCADE,
    original_answer TEXT NOT NULL,
    oracle_answer TEXT NOT NULL,
    diagnosis_label TEXT NOT NULL,
    explanation TEXT NOT NULL DEFAULT '',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS fix_map (
    failure_type TEXT PRIMARY KEY,
    fix_name TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

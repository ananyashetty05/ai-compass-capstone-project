-- Language-pair constraints and AI Compass task evaluations. ADDITIVE and IDEMPOTENT; requires 20261126 and 20261127.
-- Apply to a Neon DEVELOPMENT BRANCH first; production only after explicit authorisation.

-- Some translation models are documented only "to or from" one language. Per-direction language lists cannot express that, so it is stored explicitly.
ALTER TABLE registry_model_capabilities ADD COLUMN IF NOT EXISTS pivot_language TEXT
    CHECK (pivot_language IS NULL OR pivot_language ~ '^[a-z]{2,3}$');

-- One row per evaluation run of one model variant on one versioned dataset. Pending and failed runs are recorded as such and carry NO value.
CREATE TABLE IF NOT EXISTS registry_eval_runs (
    run_id TEXT PRIMARY KEY,
    canonical_key TEXT NOT NULL REFERENCES catalog_models (canonical_key),
    task TEXT NOT NULL,
    capability_key TEXT NOT NULL REFERENCES registry_capabilities (capability_key),
    language_tag TEXT,
    dataset_id TEXT NOT NULL,
    dataset_version TEXT NOT NULL,
    dataset_sha256 TEXT NOT NULL,
    executor TEXT NOT NULL,                        -- how the model was reached, e.g. 'openrouter', 'imported_outputs'
    endpoint_model_id TEXT NOT NULL,               -- the exact endpoint measured; another route may behave differently
    status TEXT NOT NULL CHECK (status IN ('completed', 'incomplete', 'pending', 'failed')),
    reason TEXT,
    n_cases INTEGER NOT NULL CHECK (n_cases >= 0),
    n_scored INTEGER NOT NULL CHECK (n_scored >= 0),
    metrics JSONB NOT NULL DEFAULT '{}',
    cases JSONB NOT NULL DEFAULT '[]',
    cost_usd DOUBLE PRECISION,
    started_at TIMESTAMPTZ NOT NULL,
    finished_at TIMESTAMPTZ,
    CHECK (status = 'completed' OR metrics = '{}'::jsonb),
    CHECK (n_scored <= n_cases)
);
CREATE INDEX IF NOT EXISTS registry_eval_runs_model_idx ON registry_eval_runs (canonical_key, task, started_at DESC);

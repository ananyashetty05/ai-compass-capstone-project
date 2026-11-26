-- Dynamic model-intelligence registry. ADDITIVE and IDEMPOTENT. NOT APPLIED to any database.
-- Apply to a Neon DEVELOPMENT BRANCH first; production only after explicit authorisation.
--
-- Builds on the existing catalogue (20261121_model_catalog.sql) and live registry (20261118_live_model_registry.sql):
--   providers / developers  -> catalog_developers          (reused)
--   model variants          -> catalog_models              (reused; canonical_key is the stable internal id)
--   inference endpoints     -> catalog_offerings           (reused; price and provider model id live here)
--   lifecycle + events      -> catalog_models.lifecycle, catalog_events, model_lifecycle_events (reused)
--   sync state / runs       -> catalog_sources, catalog_refresh_runs (reused)
--   execution availability  -> model_inference_verifications (reused)
--   execution telemetry     -> routing_execution_log (reused; summarised by the view at the end)
-- Only the structures that did not exist are created here. No existing table is altered or dropped.
-- Unknown is stored as NULL or status 'unknown'. Nothing here is ever back-filled with estimates.

-- Where every fact came from: one row per retrieval (API call, documentation page, manual check).
CREATE TABLE IF NOT EXISTS registry_evidence (
    evidence_id BIGSERIAL PRIMARY KEY,
    source_id TEXT NOT NULL,                       -- logical source, e.g. 'artificial_analysis', 'openai_models_api', 'elevenlabs_docs'
    source_kind TEXT NOT NULL CHECK (source_kind IN ('api', 'official_doc', 'manual', 'telemetry')),
    url TEXT,
    retrieved_at TIMESTAMPTZ NOT NULL,
    content_hash TEXT,                             -- hash of the raw payload / page text, for change detection
    attribution TEXT,                              -- text that must be shown with the data (Artificial Analysis requires it)
    verified_by TEXT,                              -- person/process for 'manual' evidence
    note TEXT
);
CREATE INDEX IF NOT EXISTS registry_evidence_source_idx ON registry_evidence (source_id, retrieved_at DESC);

-- Stable external identifiers (Artificial Analysis model/creator ids, OpenRouter ids, ...). Slugs and names change; ids do not.
CREATE TABLE IF NOT EXISTS registry_external_ids (
    system TEXT NOT NULL,                          -- 'artificial_analysis' | 'openrouter' | 'huggingface' | ...
    kind TEXT NOT NULL CHECK (kind IN ('model', 'creator')),
    external_id TEXT NOT NULL,
    external_slug TEXT,
    external_name TEXT,
    creator_external_id TEXT,
    canonical_key TEXT REFERENCES catalog_models (canonical_key),   -- NULL until matched; never auto-created from an external system
    match_status TEXT NOT NULL DEFAULT 'candidate' CHECK (match_status IN ('matched', 'candidate', 'rejected')),
    match_basis TEXT,                              -- why it was matched (e.g. 'openrouter_api_id', 'developer+normalised_name')
    first_seen_at TIMESTAMPTZ NOT NULL,
    last_seen_at TIMESTAMPTZ NOT NULL,
    raw_hash TEXT,
    PRIMARY KEY (system, kind, external_id)
);
CREATE INDEX IF NOT EXISTS registry_external_ids_model_idx ON registry_external_ids (canonical_key) WHERE canonical_key IS NOT NULL;

-- Standardised capability vocabulary and the model-specific associations. 'unknown' is a stored, explicit state.
CREATE TABLE IF NOT EXISTS registry_capabilities (
    capability_key TEXT PRIMARY KEY,
    label TEXT NOT NULL,
    definition TEXT,
    vocab_version INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS registry_model_capabilities (
    canonical_key TEXT NOT NULL REFERENCES catalog_models (canonical_key),
    capability_key TEXT NOT NULL REFERENCES registry_capabilities (capability_key),
    source_id TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('supported', 'unsupported', 'unknown')),
    evidence_id BIGINT REFERENCES registry_evidence (evidence_id),
    asserted_at TIMESTAMPTZ NOT NULL,
    PRIMARY KEY (canonical_key, capability_key, source_id)
);
CREATE INDEX IF NOT EXISTS registry_model_capabilities_cap_idx ON registry_model_capabilities (capability_key, status);

-- Language support is model-specific and scoped (text understanding, text generation, speech in/out ...).
CREATE TABLE IF NOT EXISTS registry_model_languages (
    canonical_key TEXT NOT NULL REFERENCES catalog_models (canonical_key),
    language_tag TEXT NOT NULL CHECK (language_tag ~ '^[A-Za-z]{2,3}(-[A-Za-z0-9]{2,8})*$'),
    scope TEXT NOT NULL DEFAULT 'general' CHECK (scope IN ('general', 'text', 'speech_input', 'speech_output')),
    level TEXT NOT NULL DEFAULT 'supported' CHECK (level IN ('supported', 'unsupported', 'unknown')),
    source_id TEXT NOT NULL,
    evidence_id BIGINT REFERENCES registry_evidence (evidence_id),
    asserted_at TIMESTAMPTZ NOT NULL,
    PRIMARY KEY (canonical_key, language_tag, scope, source_id)
);

-- Append-only price history. A price may belong to an inference endpoint (offering) or, for aggregator data, to the model only.
CREATE TABLE IF NOT EXISTS registry_pricing_history (
    price_id BIGSERIAL PRIMARY KEY,
    canonical_key TEXT NOT NULL REFERENCES catalog_models (canonical_key),
    offering_key TEXT REFERENCES catalog_offerings (offering_key),
    source_id TEXT NOT NULL,
    unit TEXT NOT NULL DEFAULT 'per_million_tokens' CHECK (unit IN ('per_million_tokens', 'per_1k_characters', 'per_minute_audio', 'per_image', 'per_request', 'other')),
    currency TEXT NOT NULL CHECK (currency ~ '^[A-Z]{3}$'),
    input_price DOUBLE PRECISION CHECK (input_price IS NULL OR input_price >= 0),
    output_price DOUBLE PRECISION CHECK (output_price IS NULL OR output_price >= 0),
    cache_read_price DOUBLE PRECISION CHECK (cache_read_price IS NULL OR cache_read_price >= 0),
    cache_write_price DOUBLE PRECISION CHECK (cache_write_price IS NULL OR cache_write_price >= 0),
    price_hash TEXT NOT NULL,
    evidence_id BIGINT REFERENCES registry_evidence (evidence_id),
    valid_from TIMESTAMPTZ NOT NULL,
    valid_to TIMESTAMPTZ,
    CHECK (valid_to IS NULL OR valid_to >= valid_from)
);
-- At most one open (current) price per (model, endpoint, source, unit); a changed price closes the old row and appends a new one.
CREATE UNIQUE INDEX IF NOT EXISTS registry_pricing_current_idx
    ON registry_pricing_history (canonical_key, COALESCE(offering_key, ''), source_id, unit) WHERE valid_to IS NULL;
CREATE INDEX IF NOT EXISTS registry_pricing_history_idx ON registry_pricing_history (canonical_key, valid_from DESC);

-- Metric identity: what a benchmark number means, on what scale, in which version. A value without a definition cannot be stored.
CREATE TABLE IF NOT EXISTS registry_metric_definitions (
    metric_key TEXT NOT NULL,
    metric_version TEXT NOT NULL DEFAULT '',
    source_id TEXT NOT NULL,
    name TEXT NOT NULL,
    description TEXT,
    unit TEXT,
    scale_min DOUBLE PRECISION,
    scale_max DOUBLE PRECISION,
    higher_is_better BOOLEAN,
    task_scopes TEXT[] NOT NULL DEFAULT '{}',      -- task types the metric is relevant to; empty = general-purpose, not task-specific
    PRIMARY KEY (metric_key, metric_version),
    CHECK (scale_min IS NULL OR scale_max IS NULL OR scale_max > scale_min)
);

CREATE TABLE IF NOT EXISTS registry_benchmarks (
    benchmark_id BIGSERIAL PRIMARY KEY,
    canonical_key TEXT NOT NULL REFERENCES catalog_models (canonical_key),
    metric_key TEXT NOT NULL,
    metric_version TEXT NOT NULL DEFAULT '',
    value DOUBLE PRECISION,                        -- NULL = not measured (never zero)
    source_id TEXT NOT NULL,
    evidence_id BIGINT REFERENCES registry_evidence (evidence_id),
    retrieved_at TIMESTAMPTZ NOT NULL,
    value_hash TEXT NOT NULL,
    FOREIGN KEY (metric_key, metric_version) REFERENCES registry_metric_definitions (metric_key, metric_version),
    UNIQUE (canonical_key, metric_key, metric_version, source_id, value_hash)
);
CREATE INDEX IF NOT EXISTS registry_benchmarks_current_idx ON registry_benchmarks (canonical_key, metric_key, source_id, retrieved_at DESC);

-- Execution telemetry already exists (routing_execution_log). This view only summarises it per catalogue model; it stores nothing.
CREATE OR REPLACE VIEW registry_execution_summary AS
SELECT o.canonical_key,
       l.provider,
       l.model_id,
       count(*) AS requests,
       count(*) FILTER (WHERE l.outcome = 'success') AS successes,
       percentile_cont(0.5) WITHIN GROUP (ORDER BY l.latency_ms) FILTER (WHERE l.outcome = 'success' AND l.latency_ms IS NOT NULL) AS latency_p50_ms,
       max(l.created_at) AS last_request_at
FROM routing_execution_log l
LEFT JOIN catalog_offerings o
       ON lower(o.provider) = lower(l.provider)
      AND o.offering_key = o.canonical_key || '|' || o.provider || '|' || l.model_id
WHERE l.created_at >= now() - interval '30 days'
GROUP BY o.canonical_key, l.provider, l.model_id;

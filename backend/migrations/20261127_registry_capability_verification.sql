-- Verification status, modalities and per-capability languages. ADDITIVE and IDEMPOTENT; requires 20261126_registry_intelligence.sql.
-- Apply to a Neon DEVELOPMENT BRANCH first; production only after explicit authorisation.
-- 'disputed' is also derived at read time when sources disagree (services/model_intel/capability_registry.py).
ALTER TABLE registry_model_capabilities ADD COLUMN IF NOT EXISTS verification TEXT NOT NULL DEFAULT 'unknown'
    CHECK (verification IN ('provider_documented', 'internally_tested', 'independently_benchmarked', 'third_party_reported', 'unknown', 'disputed'));
ALTER TABLE registry_model_capabilities ADD COLUMN IF NOT EXISTS input_modalities TEXT[] NOT NULL DEFAULT '{}';
ALTER TABLE registry_model_capabilities ADD COLUMN IF NOT EXISTS output_modalities TEXT[] NOT NULL DEFAULT '{}';

-- A language is a property of one capability of one model, in one direction. Hindi text support says nothing about Hindi speech output.
CREATE TABLE IF NOT EXISTS registry_capability_languages (
    canonical_key TEXT NOT NULL REFERENCES catalog_models (canonical_key),
    capability_key TEXT NOT NULL REFERENCES registry_capabilities (capability_key),
    language_tag TEXT NOT NULL CHECK (language_tag ~ '^[A-Za-z]{2,3}(-[A-Za-z0-9]{2,8})*$'),
    direction TEXT NOT NULL CHECK (direction IN ('input', 'output')),
    source_id TEXT NOT NULL,
    verification TEXT NOT NULL CHECK (verification IN ('provider_documented', 'internally_tested', 'independently_benchmarked', 'third_party_reported', 'unknown', 'disputed')),
    evidence_id BIGINT REFERENCES registry_evidence (evidence_id),
    asserted_at TIMESTAMPTZ NOT NULL,
    PRIMARY KEY (canonical_key, capability_key, language_tag, direction, source_id)
);
CREATE INDEX IF NOT EXISTS registry_capability_languages_lookup_idx ON registry_capability_languages (capability_key, direction, language_tag);

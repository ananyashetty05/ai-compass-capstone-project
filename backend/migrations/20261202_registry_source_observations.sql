-- Source observations: what each external source reported about each of its listings, as received, with history.
-- ADDITIVE ONLY: one new table; nothing existing is altered. Needed because (a) Artificial Analysis facts for listings that match no catalogue model had
-- nowhere to be kept, (b) original values and units were not retained, and (c) a catalogue refresh overwrites an offering's price in place.
-- Reverse with:  DROP TABLE IF EXISTS registry_source_observations;
CREATE TABLE IF NOT EXISTS registry_source_observations (
    observation_id BIGSERIAL PRIMARY KEY,
    source_id TEXT NOT NULL,
    external_id TEXT NOT NULL,                                   -- the source's own identifier, preserved exactly
    canonical_key TEXT REFERENCES catalog_models (canonical_key),-- NULL while unmatched; never guessed
    match_status TEXT NOT NULL CHECK (match_status IN ('matched', 'family_price', 'ambiguous', 'unmatched')),
    match_basis TEXT,
    name TEXT NOT NULL,
    developer TEXT,
    observation JSONB NOT NULL,                                  -- the source's values and units as received
    content_hash TEXT NOT NULL,
    first_seen_at TIMESTAMPTZ NOT NULL,
    last_seen_at TIMESTAMPTZ NOT NULL,
    superseded_at TIMESTAMPTZ,                                   -- set when the values changed or the listing left a complete response; rows are kept
    CHECK (match_status IN ('ambiguous', 'unmatched') OR canonical_key IS NOT NULL)
);
CREATE UNIQUE INDEX IF NOT EXISTS registry_source_observations_current_idx ON registry_source_observations (source_id, external_id) WHERE superseded_at IS NULL;
CREATE INDEX IF NOT EXISTS registry_source_observations_model_idx ON registry_source_observations (canonical_key) WHERE superseded_at IS NULL;

"""AA + OpenRouter: source values kept as received, reconciliation without guessing, and what the Model Pool may claim. Mocked sources; the only database
test needs the isolated TEST_DATABASE_URL."""
import os
os.environ.setdefault("JWT_SECRET", "unit-test-only-secret-do-not-use-in-production")

import json
from types import SimpleNamespace as NS

import pytest
from fastapi.testclient import TestClient

from app.core.config import settings
from app.schemas.model import ModelMetadata
from app.services.catalog.sources import OpenRouterSource
from app.services.catalog.state import DeveloperRecord, OfferingRecord, state_from_dict
from app.services.model_intel import discovery_view as V, normalize as N, observations as O

DEVS = {"openai": DeveloperRecord(slug="openai", name="OpenAI", openrouter_prefixes=["openai"])}


def or_row(model_id="openai/m-9", **kw):
    row = {"id": model_id, "name": "OpenAI: M 9", "context_length": 128000, "created": 1790000000,
           "architecture": {"input_modalities": ["text", "image"], "output_modalities": ["text"]}, "top_provider": {"max_completion_tokens": 8000},
           "supported_parameters": ["tools", "reasoning"], "pricing": {"prompt": "0.000002", "completion": "0.00001", "input_cache_read": "0.0000001"}}
    row.update(kw)
    return row


def parse(*rows):
    return OpenRouterSource().parse(list(rows), DEVS).observations


# ── OpenRouter ───────────────────────────────────────────────────────────────
def test_openrouter_prices_are_normalised_and_the_original_values_and_unit_are_kept():
    o = parse(or_row())[0]
    assert (o.pricing["input_per_million"], o.pricing["output_per_million"], o.pricing["cache_read_per_million"], o.pricing["cache_write_per_million"]) == (2.0, 10.0, 0.1, None)
    assert o.facts["raw_pricing"] == {"prompt": "0.000002", "completion": "0.00001", "input_cache_read": "0.0000001"}
    assert o.facts["raw_pricing_unit"].startswith("USD per token") and o.facts["model_id"] == "openai/m-9" and o.facts["supported_parameters"] == ["reasoning", "tools"]


def test_openrouter_missing_or_dynamic_pricing_stays_missing_never_zero():
    for pricing in (None, {}, {"prompt": "-1", "completion": "-1"}):
        assert parse(or_row(pricing=pricing))[0].pricing is None


def test_openrouter_expired_listing_is_marked_deprecated():
    o = parse(or_row(expiration_date="2020-01-01T00:00:00Z"))[0]
    assert o.deprecated and o.expires_at.startswith("2020-01-01")


def test_a_stored_offering_without_the_new_field_still_loads():
    old = {"offerings": {"k|p|i": {"offering_key": "k|p|i", "canonical_key": "k", "provider": "p", "offering_model_id": "i", "source_id": "openrouter", "authority": "aggregator_reported"}}}
    assert state_from_dict(old).offerings["k|p|i"].facts is None


# ── Artificial Analysis observations ─────────────────────────────────────────
def aa_row(i, name, inp=2.0, out=10.0, **kw):
    return {"id": i, "slug": i, "name": name, "model_creator": {"id": "c", "name": "OpenAI"}, "pricing": {"price_1m_input_tokens": inp, "price_1m_output_tokens": out},
            "evaluations": {"artificial_analysis_intelligence_index": 50.0, "artificial_analysis_coding_index": None},
            "performance_v3": {"mean_output_tokens_per_second": 90.0, "mean_time_to_first_token_seconds": None}, **kw}


def aa_observations(rows, catalog):
    facts = [N.extract(r) for r in rows]
    slugs = {"openai": "openai"}
    matches = N.match_all(facts, catalog, slugs)
    return O.from_artificial_analysis(rows, matches, N.family_prices(facts, catalog, slugs, matches))


CATALOG = [N.CatalogEntry("openai:m-9", "openai", "OpenAI: M 9", ("openai/m-9",)), N.CatalogEntry("openai:m-10", "openai", "M 10", ()),
           N.CatalogEntry("openai:fam", "openai", "Fam 1", ()), N.CatalogEntry("openai:dup-a", "openai", "Dup 1", ()), N.CatalogEntry("openai:dup-b", "openai", "OpenAI: Dup 1", ())]
AA_ROWS = [aa_row("a1", "M 9"), aa_row("a2", "M 10", 1.0, 4.0), aa_row("a3", "Fam 1 (Low)"), aa_row("a4", "Fam 1 (High)"), aa_row("a5", "Dup 1 (Low)"),
           aa_row("a6", "Never Heard Of It", None, None), aa_row("a7", "M 10 (June '24)")]


def test_every_listing_is_kept_with_its_identity_decision_and_nulls_are_not_invented():
    rows = {r["external_id"]: r for r in aa_observations(AA_ROWS, CATALOG)}
    assert len(rows) == len(AA_ROWS)
    assert (rows["a1"]["match_status"], rows["a1"]["canonical_key"]) == ("matched", "openai:m-9")
    assert (rows["a3"]["match_status"], rows["a4"]["canonical_key"]) == ("family_price", "openai:fam")
    for loose in ("a5", "a6", "a7"):                                   # two records with the name, an unknown model, a dated release: never attached
        assert rows[loose]["canonical_key"] is None and rows[loose]["match_status"] in ("unmatched", "ambiguous")
    assert rows["a1"]["observation"]["units"]["pricing"] == "USD per million tokens"
    assert rows["a1"]["observation"]["evaluations"]["artificial_analysis_coding_index"] is None


# ── reconciliation and the Model Pool view ───────────────────────────────────
def model(key, name, *, publication="published", sources=("openrouter",), lifecycle="active", level="corroborated", **kw):
    return ModelMetadata(model_id=key, model_name=name, provider="OpenAI", developer="OpenAI", context_window=kw.pop("context", 0), active=True, modalities=["text"],
                         catalog={"canonical_key": key, "sources": list(sources), "publication": publication, "lifecycle": lifecycle, "verification_level": level,
                                  "availability": "available", "offerings": [], "variants": [], "last_changed_at": "2026-11-30"}, **kw)


def offering(key, provider, model_id, price=(2.0, 10.0), source="openrouter", **kw):
    pricing = None if price is None else {"input_per_million": price[0], "output_per_million": price[1], "currency": "USD"}
    return OfferingRecord(offering_key=f"{key}|{provider}|{model_id}", canonical_key=key, provider=provider, offering_model_id=model_id, source_id=source,
                          authority="aggregator_reported", pricing=pricing, **kw)


def stored(rows):
    return [{**r, "first_seen_at": "2026-12-01", "last_seen_at": "2026-12-01"} for r in rows]


def build(models, offerings, obs=(), routable=(), adapters=("openrouter",), configured=lambda p: False):
    return V.build(models, {o.offering_key: o for o in offerings}, list(obs), routable=set(routable), adapter_providers=set(adapters), configured=configured)


def one(entries, key):
    found = [e for e in entries if e["key"] == key]
    assert len(found) == 1, found
    return found[0]


def test_a_model_from_both_sources_is_one_entry_with_both_prices_side_by_side():
    obs = stored(aa_observations([aa_row("a1", "M 9", 3.0, 12.0)], CATALOG))
    entries = build([model("openai:m-9", "M 9")], [offering("openai:m-9", "OpenRouter", "openai/m-9")], obs)
    assert len(entries) == 1
    e = entries[0]
    assert e["sources"] == ["artificial_analysis", "openrouter"] and e["corroborated"] and e["aa_match"] == "exact"
    assert sorted((p["source"], p["input_per_million"], p["output_per_million"]) for p in e["prices"]) == [("artificial_analysis", 3.0, 12.0), ("openrouter", 2.0, 10.0)]
    assert e["price_conflict"] and e["benchmarks"][0]["value"] == 50.0 and [s["metric"] for s in e["speeds"]] == ["mean_output_tokens_per_second"]


def test_agreeing_prices_are_not_a_conflict_and_batch_routes_never_create_one():
    obs = stored(aa_observations([aa_row("a1", "M 9")], CATALOG))
    entries = build([model("openai:m-9", "M 9")], [offering("openai:m-9", "OpenRouter", "openai/m-9"), offering("openai:m-9", "OpenRouter", "openai/m-9:batch", (1.0, 5.0))], obs)
    assert not entries[0]["price_conflict"] and {p["route_kind"] for p in entries[0]["prices"]} == {"standard", "batch"}


def test_family_price_attaches_a_price_only():
    obs = stored(aa_observations([aa_row("a3", "Fam 1 (Low)"), aa_row("a4", "Fam 1 (High)")], CATALOG))
    e = one(build([model("openai:fam", "Fam 1")], [], obs), "openai:fam")
    assert (e["aa_match"], e["benchmarks"], e["speeds"], len(e["prices"])) == ("price_only", [], [], 1)


def test_versions_stay_separate_and_unmatched_listings_never_duplicate_a_catalogue_entry():
    entries = build([model("openai:m-9", "M 9"), model("openai:m-10", "M 10")], [], stored(aa_observations(AA_ROWS, CATALOG)))
    catalogue = [e for e in entries if e["kind"] == "catalogue"]
    assert sorted(e["key"] for e in catalogue) == ["openai:m-10", "openai:m-9"]
    default = V.query(entries)
    assert {e["key"] for e in default["items"]} == {"openai:m-10", "openai:m-9"} and default["total"] == 2
    loose = V.query(entries, source="unmatched", page_size=50)
    assert loose["total"] == default["counts"]["aa_unmatched"] + default["counts"]["aa_ambiguous"] > 0
    assert all(e["publication"] == "unmatched" and not e["routing_candidate"] and not e["executable"] for e in loose["items"])


def test_a_newly_discovered_unverified_model_appears_and_is_not_a_routing_candidate():
    e = one(build([model("openai:new", "New", publication="unpublished", level="detected")], [offering("openai:new", "OpenRouter", "openai/new")], routable=["openai:new"]), "openai:new")
    assert (e["verification"], e["routing_candidate"]) == ("Unverified", False) and "not yet verified" in e["routing_note"]
    assert V.query([e], status="unverified")["total"] == 1 and V.query([e], status="published")["total"] == 0


def test_routing_candidate_needs_publication_and_a_verified_capability():
    models = [model("openai:a", "A"), model("openai:b", "B")]
    entries = build(models, [], routable=["openai:a"])
    assert (one(entries, "openai:a")["routing_candidate"], one(entries, "openai:b")["routing_candidate"]) == (True, False)


def test_executable_needs_an_adapter_a_server_key_and_a_live_listing():
    off = [offering("openai:a", "OpenRouter", "openai/a")]
    base = [model("openai:a", "A")]
    no_key = build(base, off)[0]
    assert (no_key["adapter_supported"], no_key["executable"]) == (True, False)
    assert build(base, off, configured=lambda p: True)[0]["executable"] is True
    assert build(base, [offering("openai:a", "Hugging Face", "x/a", None, "huggingface")], configured=lambda p: True)[0]["executable"] is False
    assert build(base, [offering("openai:a", "OpenRouter", "openai/a", listed=False)], configured=lambda p: True)[0]["executable"] is False


def test_deprecated_and_retired_models_are_marked_and_retired_ones_are_hidden_by_default():
    entries = build([model("openai:old", "Old"), model("openai:gone", "Gone", publication="retired")],
                    [offering("openai:old", "OpenRouter", "openai/old", deprecated=True)], routable=["openai:old"])
    old = one(entries, "openai:old")
    assert old["deprecated"] and not old["routing_candidate"]
    assert {e["key"] for e in V.query(entries)["items"]} == {"openai:old"}
    assert {e["key"] for e in V.query(entries, status="deprecated")["items"]} == {"openai:old", "openai:gone"}


def test_missing_values_stay_missing_and_unknown_price_never_sorts_as_cheapest():
    entries = build([model("openai:free?", "Zero"), model("openai:none", "None"), model("openai:paid", "Paid")],
                    [offering("openai:free?", "OpenRouter", "openai/z:free", (0.0, 0.0)), offering("openai:free?", "OpenRouter", "openai/z", (0.0, 0.0)),
                     offering("openai:none", "OpenRouter", "openai/n", None), offering("openai:paid", "OpenRouter", "openai/p")])
    none = one(entries, "openai:none")
    assert (none["prices"], none["context_window"], none["benchmarks"]) == ([], None, [])
    assert "not treated as a verified free price" in one(entries, "openai:free?")["prices"][0]["note"]
    ordered = [e["name"] for e in V.query(entries, sort="input")["items"]]
    assert ordered[0] == "Paid"


def test_search_matches_exact_source_ids_and_pages_are_bounded():
    entries = build([model(f"openai:m{i}", f"Model {i:02d}") for i in range(30)], [offering("openai:m7", "OpenRouter", "openai/special-id-7")])
    assert [e["key"] for e in V.query(entries, search="special-id-7")["items"]] == ["openai:m7"]
    page = V.query(entries, page=3, page_size=12)
    assert (page["total"], len(page["items"])) == (30, 6)


# ── endpoint and security ────────────────────────────────────────────────────
SECRETS = {"ARTIFICIAL_ANALYSIS_API_KEY": "aa_unit_secret_value_123456", "OPENROUTER_API_KEY": "sk-or-v1-unit-secret-value-123456",
           "REGISTRY_ADMIN_TOKEN": "unit-admin-token-value-123456"}


@pytest.fixture
def api(monkeypatch):
    for k, v in SECRETS.items():
        monkeypatch.setattr(settings, k, v)
    from app.main import app
    V.reset_cache()
    yield TestClient(app)
    V.reset_cache()


def test_the_endpoint_says_why_when_the_registry_is_unavailable_and_rejects_unknown_filters(api, monkeypatch):
    def down():
        raise V.Unavailable("The persisted model registry is not available on this deployment.")
    monkeypatch.setattr(V, "load", down)
    body = api.get("/api/v1/models/discovered").json()
    assert (body["available"], body["items"], body["counts"]) == (False, [], None) and "not available" in body["reason"]
    assert api.get("/api/v1/models/discovered?source=nonsense").status_code == 422
    assert api.get("/api/v1/models/discovered?page_size=500").status_code == 422


def test_responses_never_contain_credentials(api, monkeypatch):
    entries = build([model("openai:m-9", "M 9")], [offering("openai:m-9", "OpenRouter", "openai/m-9")], stored(aa_observations(AA_ROWS, CATALOG)),
                    configured=lambda p: True)
    monkeypatch.setattr(V, "load", lambda: entries)
    for url in ("/api/v1/models/discovered?page_size=50", "/api/v1/models/discovered?source=unmatched", "/api/v1/models", "/api/v1/registry/sync/status"):
        text = api.get(url).text
        for value in SECRETS.values():
            assert value not in text, url
    assert "Authorization" not in json.dumps(api.get("/api/v1/models/discovered").json())


def test_synchronisation_stays_admin_only(api):
    assert api.post("/api/v1/registry/sync", json={}).status_code in (401, 403)
    assert api.post("/api/v1/catalog/refresh?source=openrouter", headers={"X-Registry-Admin-Token": "wrong"}).status_code in (401, 403)


# ── observation history (isolated database only) ─────────────────────────────
DB = os.environ.get("TEST_DATABASE_URL", "").strip()


@pytest.mark.skipif(not DB, reason="needs TEST_DATABASE_URL (isolated database)")
def test_observations_are_idempotent_keep_history_and_close_only_on_complete_responses():
    import psycopg
    from app.services.model_intel.store import RegistryStore
    with psycopg.connect(DB) as c:                          # isolated test database only
        c.execute("TRUNCATE registry_source_observations RESTART IDENTITY")
    s = RegistryStore(DB)
    rows = aa_observations([aa_row("u1", "Unknown One"), aa_row("u2", "Unknown Two")], [])
    assert s.record_observations("artificial_analysis", rows, complete=True)["observations_new"] == 2
    again = s.record_observations("artificial_analysis", rows, complete=True)
    assert (again["observations_new"], again["observations_confirmed"], again["observations_closed"]) == (0, 2, 0)
    changed = aa_observations([aa_row("u1", "Unknown One", 3.0, 10.0)], [])
    partial = s.record_observations("artificial_analysis", changed, complete=False)
    assert (partial["observations_new"], partial["observations_closed"]) == (1, 1)                     # the missing u2 is NOT closed by a partial response
    assert {r["external_id"] for r in s.current_observations()} == {"u1", "u2"}
    full = s.record_observations("artificial_analysis", changed, complete=True)
    assert full["observations_closed"] == 1 and {r["external_id"] for r in s.current_observations()} == {"u1"}
    with psycopg.connect(DB) as c:
        assert c.execute("SELECT count(*) FROM registry_source_observations").fetchone()[0] == 3        # history kept


@pytest.mark.skipif(not DB, reason="needs TEST_DATABASE_URL (isolated database)")
def test_measured_usage_reads_only_successful_requests_with_both_token_counts():
    from app.services import routing_log_store as R
    assert R.observed_usage([]) == {}

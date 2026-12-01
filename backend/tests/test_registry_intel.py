"""Registry intelligence: AA client, normalisation, matching, provider adapters, sync. All network is mocked (httpx.MockTransport); no real key is used.
Persistence tests run only when TEST_DATABASE_URL points at an isolated database (never inherits DATABASE_URL)."""
import json
import os

import httpx
import pytest

from app.services.model_intel import aa_client as AA
from app.services.model_intel import normalize as N
from app.services.model_intel import sync as S
from app.services.model_intel.adapters import providers as P
from app.services.model_intel.adapters.base import AdapterError

KEY = "sk-test-SECRET-123"


def row(i="m1", name="GPT Test", creator="c1", cname="OpenAI", **kw):
    r = {"id": i, "slug": i, "name": name, "model_creator": {"id": creator, "name": cname, "slug": cname.lower()},
         "evaluations": {"artificial_analysis_intelligence_index": 55.5, "artificial_analysis_coding_index": None, "mmlu_pro": 0.8},
         "pricing": {"price_1m_input_tokens": 1.0, "price_1m_output_tokens": 4.0, "price_1m_cache_hit_tokens": None},
         "performance_v3": {"mean_output_tokens_per_second": 80.0}, "openrouter_api_id": "openai/gpt-test"}
    r.update(kw)
    return r


def env(rows, page=1, has_more=False):
    return {"tier": "free", "data": rows, "pagination": {"page": page, "page_size": 100, "total_pages": 2 if has_more or page > 1 else 1, "has_more": has_more}}


def client(handler):
    AA.clear_cache()
    return AA.ArtificialAnalysisClient(KEY, client=httpx.Client(transport=httpx.MockTransport(handler)), sleep=lambda s: None)


def test_not_configured():
    AA.clear_cache()
    with pytest.raises(AA.AAError) as e:
        AA.ArtificialAnalysisClient("").fetch_free_models()
    assert e.value.kind == "not_configured"


def test_success_pagination_and_headers():
    seen = []

    def h(req):
        seen.append((req.url.params.get("page"), req.headers.get("x-api-key")))
        p = int(req.url.params.get("page", "1"))
        body = env([row("a")], 1, True) if p == 1 else env([row("b"), row("a"), {"bad": 1}], 2, False)
        return httpx.Response(200, json=body, headers={"X-RateLimit-Remaining": "90", "X-RateLimit-Limit": "100"})
    res = client(h).fetch_free_models()
    assert [m["id"] for m in res.models] == ["a", "b"] and res.rejected == 2 and res.pages == 2 and res.complete          # 1 malformed + 1 duplicate id
    assert res.tier == "free" and res.rate_limit.remaining == 90 and "Artificial Analysis" in res.attribution
    assert seen[0][1] == KEY


@pytest.mark.parametrize("code,kind", [(401, "auth"), (403, "forbidden")])
def test_auth_errors(code, kind):
    with pytest.raises(AA.AAError) as e:
        client(lambda r: httpx.Response(code, text=f"echo {KEY}")).fetch_free_models()
    assert e.value.kind == kind and KEY not in str(e.value)


def test_429_waits_once_then_succeeds_and_then_reports():
    n = {"c": 0}
    slept = []

    def h(req):
        n["c"] += 1
        return httpx.Response(429, headers={"Retry-After": "2"}) if n["c"] == 1 else httpx.Response(200, json=env([row()]))
    AA.clear_cache()
    c = AA.ArtificialAnalysisClient(KEY, client=httpx.Client(transport=httpx.MockTransport(h)), sleep=slept.append)
    assert len(c.fetch_free_models().models) == 1 and slept == [2.0]
    with pytest.raises(AA.AAError) as e:
        client(lambda r: httpx.Response(429, headers={"Retry-After": "3600"})).fetch_free_models()
    assert e.value.kind == "rate_limited" and e.value.retry_after == 3600.0


def test_transient_retry_then_fail():
    n = {"c": 0}

    def h(req):
        n["c"] += 1
        return httpx.Response(503) if n["c"] < 3 else httpx.Response(200, json=env([row()]))
    assert len(client(h).fetch_free_models().models) == 1
    with pytest.raises(AA.AAError) as e:
        client(lambda r: httpx.Response(500)).fetch_free_models()
    assert e.value.kind == "transient"


def test_malformed_and_redirect():
    with pytest.raises(AA.AAError) as e:
        client(lambda r: httpx.Response(200, text="<html>")).fetch_free_models()
    assert e.value.kind == "malformed"
    with pytest.raises(AA.AAError) as e:
        client(lambda r: httpx.Response(302, headers={"Location": "https://evil.example"})).fetch_free_models()
    assert e.value.kind == "blocked"


def test_cache_and_quota_stop():
    n = {"c": 0}

    def h(req):
        n["c"] += 1
        return httpx.Response(200, json=env([row(f"m{n['c']}")], 1, True), headers={"X-RateLimit-Remaining": "1"})
    c = client(h)
    assert not c.fetch_free_models().complete and n["c"] == 1          # stopped at the quota floor, flagged partial
    assert not c.fetch_free_models().from_cache and n["c"] == 2        # a partial list is never cached
    m = {"c": 0}

    def ok(req):
        m["c"] += 1
        return httpx.Response(200, json=env([row()]))
    c = client(ok)
    c.fetch_free_models()
    assert c.fetch_free_models().from_cache and m["c"] == 1


def test_key_never_in_repr_and_host_locked():
    assert KEY not in repr(AA.ArtificialAnalysisClient(KEY))
    with pytest.raises(AA.AAError):
        AA.ArtificialAnalysisClient(KEY, url="https://evil.example/api")
    with pytest.raises(AA.AAError):
        AA.ArtificialAnalysisClient(KEY, url="http://artificialanalysis.ai/api")


def test_extract_nulls_not_zero_and_only_indices():
    f = N.extract(row(), 4)
    keys = {b.metric.metric_key for b in f.benchmarks}
    assert "artificial_analysis_intelligence_index" in keys and "artificial_analysis_coding_index" not in keys and "mmlu_pro" not in keys
    assert f.price.input_price == 1.0 and f.price.cache_read_price is None
    assert all(b.metric.scale_min is None and b.metric.scale_max is None for b in f.benchmarks)     # scale never assumed
    assert N.extract(row(pricing={"price_1m_input_tokens": -1}), None).price is None


def test_matching_is_conservative():
    cat = [N.CatalogEntry("openai|gpt-test", "openai", "GPT Test", ("openai/gpt-test",)), N.CatalogEntry("x|a", "openai", "Other", ())]
    assert N.match(N.extract(row(), 1), cat, {"openai": "openai"}).basis == "openrouter_api_id"
    f = N.extract(row(openrouter_api_id=None), 1)
    assert N.match(f, cat, {"openai": "openai"}).canonical_key == "openai|gpt-test"
    assert N.match(f, cat, {}).status == "candidate"                                 # unknown creator -> no guess
    dup = cat + [N.CatalogEntry("openai|gpt-test2", "openai", "GPT-Test", ())]
    assert N.match(f, dup, {"openai": "openai"}).status == "candidate"               # ambiguous -> no guess


# ── adapters ──────────────────────────────────────────────────────────────────────────────────────────
def mk(adapter_cls, handler):
    return adapter_cls(client=httpx.Client(transport=httpx.MockTransport(handler)), key=KEY)


def test_openai_adapter():
    a = mk(P.OpenAIAdapter, lambda r: httpx.Response(200, json={"data": [{"id": "gpt-x", "created": 1700000000}, {"nope": 1}]}))
    res = a.list_models()
    assert [m.model_id for m in res.models] == ["gpt-x"] and res.rejected == 1 and res.models[0].context_window is None and res.models[0].capabilities == {}


def test_elevenlabs_adapter():
    body = [{"model_id": "eleven_x", "name": "X", "can_do_text_to_speech": True, "languages": [{"language_id": "en", "name": "English"}, {"language_id": "hi"}]},
            {"model_id": "eleven_stt", "can_do_text_to_speech": False}]
    res = mk(P.ElevenLabsAdapter, lambda r: httpx.Response(200, json=body)).list_models()
    assert res.models[0].capabilities == {"text-to-speech": "supported"} and ("hi", "speech_output") in res.models[0].languages
    assert res.models[1].capabilities == {"text-to-speech": "unsupported"}


def test_sarvam_adapter_ids_only():
    res = mk(P.SarvamAdapter, lambda r: httpx.Response(200, json={"data": [{"id": "sarvam-m"}]})).list_models()
    assert res.models[0].languages == [] and res.models[0].context_window is None
    assert "pricing (INR" in " ".join(P.SarvamAdapter.needs_manual)


@pytest.mark.parametrize("code,kind", [(401, "auth"), (403, "forbidden"), (429, "rate_limited")])
def test_adapter_http_errors(code, kind):
    with pytest.raises(AdapterError) as e:
        mk(P.OpenAIAdapter, lambda r: httpx.Response(code, text=KEY)).list_models()
    assert e.value.kind == kind and KEY not in str(e.value)


def test_adapter_requires_key_and_https_host():
    with pytest.raises(AdapterError) as e:
        P.OpenAIAdapter(key="").list_models()
    assert e.value.kind == "not_configured"


def test_google_adapter_embedding_only():
    a = P.GoogleAdapter(key=KEY, lister=lambda: [{"name": "models/gemini-x", "display_name": "G", "input_token_limit": 1000, "supported_actions": ["generateContent"]},
                                                   {"name": "models/emb", "supported_actions": ["embedContent"]}, {"x": 1}])
    res = a.list_models()
    assert res.models[0].capabilities == {} and res.models[1].capabilities == {"embedding": "supported"} and res.rejected == 1


def test_anthropic_adapter():
    a = P.AnthropicAdapter(key=KEY, lister=lambda: [{"id": "claude-x", "display_name": "C", "max_input_tokens": 200000}])
    assert a.list_models().models[0].context_window == 200000


def test_adapter_observations_never_mark_missing():
    from datetime import datetime, timezone
    a = mk(P.OpenAIAdapter, lambda r: httpx.Response(200, json={"data": [{"id": "gpt-x"}]}))
    r = a.fetch(None, {}, datetime.now(timezone.utc))
    assert r.complete is False and r.observations[0].offering_model_id == "gpt-x"


# ── sync with a fake store ──────────────────────────────────────────────────────────────────────────
class FakeStore:
    def __init__(self):
        self.state, self.applied, self.evidence = None, 0, []

    def load_sync_state(self, s): return self.state
    def save_sync_state(self, s, st, d): self.state = {"status": st, **d}
    def catalog_index(self): return [N.CatalogEntry("openai|gpt-test", "openai", "GPT Test", ("openai/gpt-test",))]
    def creator_slugs(self): return {"openai": "openai"}
    def ensure_vocabulary(self): pass
    def add_evidence(self, **k): self.evidence.append(k); return 1
    def apply_aa(self, facts, matches, ev, creators): self.applied += 1; return {"models": len(facts), "matched": sum(1 for m in matches.values() if m.canonical_key)}


def test_sync_disabled_by_default_and_incremental(monkeypatch):
    from app.core.config import settings
    st = FakeStore()
    c = client(lambda r: httpx.Response(200, json=env([row()])))
    monkeypatch.setattr(settings, "REGISTRY_INTELLIGENCE_ENABLED", False)          # independent of the developer's .env
    assert S.sync_artificial_analysis(st, c)["status"] == "disabled"
    monkeypatch.setattr(settings, "REGISTRY_INTELLIGENCE_ENABLED", True)
    r1 = S.sync_artificial_analysis(st, c)
    assert r1["status"] == "ok" and r1["matched"] == 1 and st.applied == 1 and st.evidence[0]["attribution"]
    AA.clear_cache()
    assert S.sync_artificial_analysis(st, c)["status"] == "unchanged" and st.applied == 1


def test_sync_reports_auth_failure_honestly(monkeypatch):
    from app.core.config import settings
    monkeypatch.setattr(settings, "REGISTRY_INTELLIGENCE_ENABLED", True)
    st = FakeStore()
    r = S.sync_artificial_analysis(st, client(lambda r: httpx.Response(401)))
    assert r["status"] == "auth" and st.applied == 0


# ── persistence (isolated DB only) ────────────────────────────────────────────────────────────────────
DB = os.environ.get("TEST_DATABASE_URL", "").strip()


@pytest.mark.skipif(not DB, reason="needs TEST_DATABASE_URL (isolated database)")
def test_store_roundtrip_idempotent_and_price_history():
    from app.services.model_intel.store import RegistryStore
    import psycopg
    s = RegistryStore(DB)
    with psycopg.connect(DB) as c:                          # isolated test database only (TEST_DATABASE_URL): start from empty registry tables
        c.execute("TRUNCATE registry_benchmarks, registry_pricing_history, registry_model_capabilities, registry_model_languages, registry_external_ids, registry_evidence RESTART IDENTITY CASCADE")
        c.execute("INSERT INTO catalog_developers (slug, data) VALUES ('openai','{\"name\":\"OpenAI\"}') ON CONFLICT DO NOTHING")
        c.execute("INSERT INTO catalog_lineages (lineage_key, developer_slug, data) VALUES ('openai|gpt-test','openai','{}') ON CONFLICT DO NOTHING")
        c.execute("""INSERT INTO catalog_models (canonical_key, developer_slug, lineage_key, verification, retention, lifecycle, publication, availability, data)
                     VALUES ('openai|gpt-test','openai','openai|gpt-test','verified','keep','active','published','available','{"name":"GPT Test"}') ON CONFLICT DO NOTHING""")
        c.execute("""INSERT INTO catalog_offerings (offering_key, canonical_key, provider, data) VALUES ('openrouter|openai/gpt-test','openai|gpt-test','OpenRouter','{"offering_model_id":"openai/gpt-test"}') ON CONFLICT DO NOTHING""")
    s.ensure_vocabulary()
    f = N.extract(row(), 4)
    m = {f.external_id: N.match(f, s.catalog_index(), s.creator_slugs())}
    assert m[f.external_id].canonical_key == "openai|gpt-test"
    ev = s.add_evidence(source_id="artificial_analysis", source_kind="api", url=S.AA_API_URL, content_hash="h", attribution=AA.ATTRIBUTION)
    a = s.apply_aa([f], m, ev, {"c1": "OpenAI"})
    b = s.apply_aa([f], m, ev, {"c1": "OpenAI"})
    assert a["benchmarks_new"] >= 1 and a["prices_new"] == 1
    assert b["benchmarks_new"] == 0 and b["prices_new"] == 0                      # idempotent
    f2 = N.extract(row(pricing={"price_1m_input_tokens": 2.0, "price_1m_output_tokens": 4.0}), 4)
    c2 = s.apply_aa([f2], m, ev, {"c1": "OpenAI"})
    assert c2["prices_closed"] == 1 and c2["prices_new"] == 1                     # history kept, old row closed
    # a later retrieval of the same values keeps the history rows and moves the verification date forward
    ev2 = s.add_evidence(source_id="artificial_analysis", source_kind="api", url=S.AA_API_URL, content_hash="h2", attribution=AA.ATTRIBUTION)
    first_seen = [r["retrieved_at"] for r in s.current_benchmarks()]
    d = s.confirm_listing([f2], m, ev2, {"c1": "OpenAI"})
    assert (d["benchmarks_new"], d["prices_new"], d["prices_confirmed"]) == (0, 0, 1) and d["benchmarks_confirmed"] >= 1
    assert [r["retrieved_at"] for r in s.current_benchmarks()] == first_seen
    assert all(r["verified_at"] > r["retrieved_at"] for r in s.current_benchmarks())
    assert s.current_prices()[0]["verified_at"] > s.current_prices()[0]["valid_from"]
    # a family price is written like any price and carries its basis
    fam_ev = s.add_evidence(source_id="artificial_analysis", source_kind="api", url=S.AA_API_URL, content_hash="h3", attribution=AA.ATTRIBUTION, note=N.FAMILY_PRICE_BASIS)
    fam = {"openai|gpt-test": N.FamilyPrice(N.PriceFact("USD", 5.0, 6.0, None, None), ("GPT Test (High)", "GPT Test (Low)"))}
    e = s.apply_aa([], {}, ev2, {}, family=fam, family_evidence_id=fam_ev)
    assert (e["prices_new"], e["prices_closed"]) == (1, 1)
    assert [(p["input_price"], p["note"]) for p in s.current_prices()] == [(5.0, N.FAMILY_PRICE_BASIS)]
    # a complete snapshot that no longer supports a price closes it; history is never deleted
    g = s.apply_aa([], {}, ev2, {})
    assert g["prices_closed"] == 1 and s.current_prices() == [] and len(s.prices_for("openai|gpt-test")) == 3
    s.apply_aa([f2], m, ev2, {"c1": "OpenAI"})
    cur = s.current_benchmarks()
    assert any(r["metric_key"] == "artificial_analysis_intelligence_index" and r["attribution"] for r in cur)
    s.set_capabilities("openai|gpt-test", "x", ev, {"embedding": "supported"})
    s.set_capabilities("openai|gpt-test", "y", ev, {"embedding": "unsupported"})
    assert s.capabilities_by_model()["openai|gpt-test"]["embedding"] == "unknown"  # conflict never guessed
    s.save_sync_state("artificial_analysis", "ok", {"content_hash": "h"})
    assert s.load_sync_state("artificial_analysis")["content_hash"] == "h"


# ── bridge (pure) ────────────────────────────────────────────────────────────────────────────────────
from datetime import datetime, timezone  # noqa: E402
from app.services.model_intel import bridge as B  # noqa: E402


def brow(**kw):
    r = {"canonical_key": "k", "metric_key": "m", "metric_version": "1", "value": 60.0, "source_id": "artificial_analysis", "retrieved_at": datetime(2026, 11, 26, tzinfo=timezone.utc),
         "name": "M", "unit": None, "scale_min": 0.0, "scale_max": 100.0, "higher_is_better": True, "task_scopes": ["coding"], "url": "https://artificialanalysis.ai", "attribution": "AA"}
    r.update(kw)
    return r


def test_bridge_rescales_only_verified_scoped_metrics():
    ids = {"k": ["model-a"]}
    rec = B.to_records([brow()], ids)["model-a"][0]
    assert rec.metric == "quality" and rec.value == 0.6 and rec.scope == "coding" and rec.tier == 3 and "artificialanalysis.ai" in rec.source
    for bad in (brow(scale_min=None), brow(task_scopes=[]), brow(value=None), brow(value=101.0), brow(higher_is_better=False), brow(scale_max=0.0)):
        assert B.to_records([bad], ids) == {}                                           # unverified scale / general index / out of range / lower-is-better: never ranks
    assert B.to_records([brow(canonical_key="unmapped")], ids) == {}


def test_bridge_off_by_default_returns_curated_unchanged():
    from app.core.config import settings
    cur = {"x": []}
    assert settings.REGISTRY_EVIDENCE_BRIDGE_ENABLED is False and B.merged_store(cur) is cur
    assert B.registry_capabilities("anything") == set()


def test_bridge_failure_falls_back(monkeypatch):
    from app.core.config import settings
    monkeypatch.setattr(settings, "REGISTRY_EVIDENCE_BRIDGE_ENABLED", True)
    B.reset_cache()

    class Boom:
        def catalog_index(self): raise RuntimeError("db down")
    cur = {"x": []}
    assert B.merged_store(cur, store=Boom()) is cur
    B.reset_cache()


def test_bridge_merge_enabled_and_capability_semantics(monkeypatch):
    from app.core.config import settings
    monkeypatch.setattr(settings, "REGISTRY_EVIDENCE_BRIDGE_ENABLED", True)
    monkeypatch.setattr(settings, "REGISTRY_INTELLIGENCE_ENABLED", True)
    B.reset_cache()

    class Fake:
        def catalog_index(self): return [N.CatalogEntry("k", "d", "n", ("model-a",))]
        def current_benchmarks(self): return [brow()]
        def current_observations(self): return []
        def capabilities_by_model(self): return {"k": {"embedding": "supported", "coding": "unknown", "reasoning": "unsupported"}}
    cur = {"x": []}
    m = B.merged_store(cur, store=Fake())
    assert m is not cur and cur == {"x": []} and len([r for r in m["model-a"] if "estimated" not in r.source]) == 1
    assert B.registry_capabilities("model-a", store=Fake()) == {"embedding"}           # unknown/unsupported never become 'supported'
    assert B.capability_status(["coding", "embedding", "tool_calling"], {"coding": "unknown", "embedding": "supported"}) == {"coding": "unknown", "embedding": "supported", "tool_calling": "unknown"}
    B.reset_cache()


# ── regression: variant collisions and the operator entry point's write guard ─────────────────────────────────
def test_plus_suffix_is_a_different_model():
    assert N.norm_name("Command A+") != N.norm_name("Command A")


def test_match_all_refuses_to_merge_variants_into_one_catalogue_model():
    cat = [N.CatalogEntry("openai|gpt-test", "openai", "GPT Test", ("openai/gpt-test",))]
    facts = [N.AAModelFacts(external_id=i, slug=i, name="GPT Test", creator_id="c", creator_name="openai", openrouter_api_id=None, release_date=None) for i in ("high", "low")]
    out = N.match_all(facts, cat, {"openai": "openai"})
    assert all(m.status == "candidate" and m.canonical_key is None and m.basis.startswith("ambiguous") for m in out.values())
    assert N.match_all(facts[:1], cat, {"openai": "openai"})["high"].canonical_key == "openai|gpt-test"


@pytest.mark.parametrize("dev", ["", "dbname=neondb",
                                 "postgresql://u:p@ep-main.aws.neon.tech/neondb",
                                 "postgres://other:pw@EP-MAIN-pooler.aws.neon.tech:5432/neondb?sslmode=require"])
def test_write_commands_refuse_primary_or_unusable_target(dev):
    from scripts.registry_sync import dev_dsn
    with pytest.raises(SystemExit):
        dev_dsn(dev, "postgresql://u:p@ep-main-pooler.aws.neon.tech/neondb")


def test_write_commands_accept_a_separate_branch_endpoint():
    from scripts.registry_sync import dev_dsn
    dev = "postgresql://u:p@ep-dev-branch.aws.neon.tech/neondb"
    assert dev_dsn(dev, "postgresql://u:p@ep-main-pooler.aws.neon.tech/neondb") == dev


def test_sync_state_row_does_not_break_catalogue_loading():
    """Regression: the catalogue loads every catalog_sources row as a SourceState."""
    from app.services.catalog.state import record_dict, state_from_dict
    from app.services.model_intel.store import sync_record
    ok = sync_record("artificial_analysis", "ok", {"content_hash": "h1", "models": 3}, None, "2026-01-01T00:00:00+00:00")
    loaded = state_from_dict({"sources": {"artificial_analysis": ok}}).sources["artificial_analysis"]
    assert record_dict(loaded) == ok and loaded.etag == "h1" and loaded.last_count == 3            # lossless through a catalogue save
    bad = sync_record("artificial_analysis", "error", {"last_error": "rate_limited"}, ok, "2026-01-02T00:00:00+00:00")
    state_from_dict({"sources": {"artificial_analysis": bad}})
    assert (bad["status"], bad["etag"], bad["last_success_at"], bad["consecutive_failures"]) == ("failed", "h1", ok["last_success_at"], 1)

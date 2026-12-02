"""The supplied APIMODELS snapshot: parsing, exact identity, provenance, history, and the unchanged router's response. Fixtures only; no network, no model calls."""
from datetime import date
from pathlib import Path

import pytest

from app.core.config import settings
from app.services import model_metrics as MM
from app.services.model_intel import apimodels_snapshot as A, bridge, normalize as N, sync as S
from app.services.routing_engine import scoring
from tests.engine_helpers import mk, prefs, profile

TODAY = date(2026, 12, 3)
REAL = Path(__file__).resolve().parents[1] / "app" / "data" / "snapshots" / "apimodels_2026-12-02.md"
CATALOG = [N.CatalogEntry("acme:one", "acme", "Acme: One", ("acme/one-1", "acme/one-1:batch", "acme/one-1:free")),
           N.CatalogEntry("acme:one-1b", "acme", "One 1.1", ("acme/one-1.1",)),
           N.CatalogEntry("acme:twin-a", "acme", "Twin", ("acme/twin",)), N.CatalogEntry("zeta:twin-b", "zeta", "Twin", ("twin",)),
           N.CatalogEntry("acme:dup-a", "acme", "Dup", ("acme/dup",)), N.CatalogEntry("acme:dup-b", "acme", "Dup", ("dup-2",)),
           N.CatalogEntry("zeta:voice", "zeta", "Voice v2", ("voice_v2",)),
           N.CatalogEntry("acme:dated", "acme", "Dated 0901", ("acme/dated-0901",))]
IDS = {e.canonical_key: list(e.offering_ids) for e in CATALOG}
NAMES = {e.canonical_key: e.name for e in CATALOG}
TEXT = """# Title
- Snapshot captured: 2026-12-02

## 1. Image models
| Model | 30-day success rate |
|---|---:|
| Pixel Thing | 99.9% |

## 3. Language models
| Model | 30-day success rate |
|---|---:|
| One | 99.5% |
| One 1.1 | 98.1% |
| Twin | 99.0% |
| Dup | 97.5% |
| Dated | 97.0% |
| Unknown Model | 99.9% |

## 4. Audio models
| Model | 30-day success rate |
|---|---:|
| Voice v2 | 99.9% |

# Part B — instructions
| Not A Model | 12.0% |
"""


def rows(text=TEXT):
    date_, parsed = A.parse(text, "x.md")
    return [{**r, "last_seen_at": date_} for r in A.observations(parsed, CATALOG)]


class Store:
    def __init__(self, found=()): self.rows, self.recorded = list(found), []
    def catalog_index(self): return CATALOG
    def creator_slugs(self): return {}
    def current_benchmarks(self): return []
    def current_observations(self): return self.rows
    def save_sync_state(self, *a): pass
    def record_observations(self, source, new, complete):
        self.recorded.append((source, new, complete))
        self.rows = [r for r in self.rows if r["source_id"] != source] + [{**r, "last_seen_at": "2026-12-03"} for r in new]
        return {"observations_new": len(new)}


@pytest.fixture
def bridge_on(monkeypatch):
    monkeypatch.setattr(settings, "REGISTRY_EVIDENCE_BRIDGE_ENABLED", True)
    monkeypatch.setattr(settings, "BENCHMARK_EVIDENCE_ENABLED", False)
    bridge.reset_cache()
    yield
    bridge.reset_cache()


# ── parsing ──────────────────────────────────────────────────────────────────
def test_every_category_row_name_and_value_of_the_supplied_file_is_kept_exactly():
    snapshot_date, parsed = A.read_file(REAL)
    assert snapshot_date == "2026-12-02" and len(parsed) == 76
    count = {c: sum(r["category"] == c for r in parsed) for c in A.CATEGORIES}
    assert count == {"image": 21, "video": 10, "language": 33, "audio": 10, "embedding": 2}
    by = {(r["category"], r["name"]): r["success_percent"] for r in parsed}
    assert by[("language", "Claude Opus 4.8")] == 99.3 and by[("language", "Gemini 3.8 Flash")] == 98.4 and by[("audio", "Suno Music (v5 & v6)")] == 98.3
    assert by[("image", "Doubao Seedream 5.0 Pro")] == 98.5 and by[("embedding", "Text Embedding 3 Small")] == 99.9 and len(by) == 76


def test_only_the_data_tables_are_read_and_a_missing_date_or_a_bad_value_is_refused():
    assert "Not A Model" not in [r["name"] for r in A.parse(TEXT)[1]]
    with pytest.raises(A.SnapshotError):
        A.parse(TEXT.replace("Snapshot captured: 2026-12-02", ""))
    with pytest.raises(A.SnapshotError):
        A.parse(TEXT.replace("99.9%", "104%", 1))
    with pytest.raises(A.SnapshotError):
        A.parse(TEXT.replace("| Twin | 99.0% |", "| One | 99.0% |"))


# ── identity ─────────────────────────────────────────────────────────────────
def test_only_an_exact_name_matches_and_nothing_is_forced():
    got = {r["name"]: (r["match_status"], r["canonical_key"]) for r in rows()}
    assert got["One"] == ("matched", "acme:one") and got["One 1.1"] == ("matched", "acme:one-1b")           # a different version is a different model
    assert got["Twin"][0] == "ambiguous" and got["Twin"][1] is None                                          # two catalogue models of different developers share the name: none is chosen
    assert got["Unknown Model"][0] == "unmatched" and got["Pixel Thing"][0] == "unmatched" and got["Dated"][0] == "unmatched"
    assert got["Voice v2"] == ("matched", "zeta:voice")
    assert got["Dup"][0] == "matched"                                                                        # two records of ONE developer with this exact name are one model
    assert {r["name"]: r["observation"]["also_keys"] for r in rows()}["Dup"] == ["acme:dup-b"]
    assert all("fuzzy" not in r["match_basis"] or "no alias table or fuzzy" in r["match_basis"] for r in rows())


# ── provenance and units ─────────────────────────────────────────────────────
def test_the_stored_observation_carries_provenance_gateway_scope_and_unknowns_stay_unknown():
    o = next(r for r in rows() if r["name"] == "One")["observation"]
    assert (o["success_percent"], o["unit"], o["metric"], o["source"], o["gateway"], o["window_days"], o["snapshot_date"], o["category"]) == (
        99.5, "percent", "operational_success_rate", "APIMODELS", "apimodels", 30, "2026-12-02", "language")
    assert o["sample_size"] is None and o["window_start"] is None and o["window_end"] is None
    assert "manually supplied" in o["provenance"] and "not scraped" in o["provenance"] and "not the model's own reliability" in o["limits"]
    assert o["url"] == "https://apimodels.app/reliability"


# ── the evidence record ──────────────────────────────────────────────────────
def test_a_matched_row_becomes_one_reliability_record_for_the_models_own_ids_only():
    store = A.to_records(rows(), IDS, NAMES)
    assert set(store) == {"acme/one-1", "acme/one-1.1", "voice_v2", "acme/dup", "dup-2"}                    # no :batch, no :free, no ambiguous, no unmatched, no dated model
    r = store["acme/one-1"][0]
    assert (r.metric, r.value, r.unit, r.tier, r.date, r.kind, r.scope, r.sample_size) == (
        "reliability", 0.995, "0-1 gateway success rate over 30 days", 3, "2026-12-02", "telemetry", "all", None)
    assert "APIMODELS gateway" in r.source and "reporting period unknown" in r.method and "sample size unknown" in r.method
    assert store["acme/one-1.1"][0].value == 0.981                                      # never the neighbouring version's figure


def test_the_bridge_hands_it_to_the_existing_router_and_the_reliability_cell_uses_it(bridge_on):
    merged = bridge.merged_store({}, store=Store(rows()))
    p = profile()
    cell = lambda model, day=TODAY: scoring.score_candidates([mk(model, q=None, rel=None)], p, prefs(p, weight_overrides={"reliability": 10}), evidence_store=merged,
                                                              today=day)[0][0]
    c = cell("acme/one-1")
    assert c.evidence["reliability"].raw_value == 0.995 and c.evidence["reliability"].used_in_ranking and c.utilities["reliability"] == 0.995
    assert cell("acme/one-1.1").utilities["reliability"] == 0.981
    assert cell("acme/one-1:batch").utilities["reliability"] is None                    # a variant offering gets nothing
    twin = cell("acme/twin")                                                           # ambiguous: no exact figure; only the labelled developer-proxy estimate (median of 3)
    assert twin.utilities["reliability"] == 0.981 and "proxy" in twin.evidence["reliability"].note.lower() + (twin.evidence["reliability"].method or "").lower() + (twin.evidence["reliability"].source or "").lower()
    assert cell("acme/one-1", date(2027, 2, 1)).evidence["reliability"].status == "stale"      # the existing 30-day window


def test_with_the_bridge_off_nothing_reaches_the_router(monkeypatch):
    monkeypatch.setattr(settings, "REGISTRY_EVIDENCE_BRIDGE_ENABLED", False)
    curated = {}
    assert bridge.merged_store(curated, store=Store(rows())) is curated


def test_the_model_pool_shows_the_record_the_router_scores_with_its_scope(bridge_on):
    merged = bridge.merged_store({}, store=Store(rows()))
    entry = {"model_ids": [{"id": "acme/one-1", "provider": "Acme"}], "prices": [], "task_results": []}
    m = MM.for_api_model(entry, store=merged, today=TODAY)["metrics"]["operational_success"]
    assert m["value"] == 0.995 and m["use"] == "rankable" and "APIMODELS" in m["source"] and m["verified_at"] == "2026-12-02"
    assert "gateway" in (m["method"] or "") and "30" in (m["method"] or "") and "not the model's own reliability" in (m["note"] or "")
    other = {"model_ids": [{"id": "acme/twin", "provider": "Acme"}], "prices": [], "task_results": []}
    assert MM.for_api_model(other, store=merged, today=TODAY)["metrics"]["operational_success"]["status"] != "documented"


# ── import, repeat, history ──────────────────────────────────────────────────
def test_importing_twice_adds_nothing_and_a_newer_snapshot_is_kept_beside_the_old(tmp_path):
    f = tmp_path / "a.md"
    f.write_text(TEXT)
    store = Store()
    first = S.import_apimodels_snapshot(store, f)
    assert first["status"] == "ok" and (first["listed"], first["matched"], first["ambiguous"], first["unmatched"]) == (8, 4, 1, 3)
    again = S.import_apimodels_snapshot(store, f)                                        # same content: the store's own idempotence decides
    assert again["status"] == "ok" and store.recorded[0][1] == store.recorded[1][1]
    older = tmp_path / "b.md"
    older.write_text(TEXT.replace("2026-12-02", "2026-11-01"))
    assert S.import_apimodels_snapshot(store, older)["status"] == "older_snapshot" and len(store.recorded) == 2
    assert S.import_apimodels_snapshot(store, tmp_path / "missing.md")["status"] == "failed"


# ── products: an estimate with a named process, used by the router ───────────
def test_a_product_gets_the_median_figure_of_its_own_model_family_as_a_labelled_estimate_the_router_uses(bridge_on):
    from app.services.model_intel import product_evidence as PE
    observed = [{"source_id": A.SOURCE_ID, "canonical_key": k, "match_status": "matched", "observation": {"name": n, "category": "language", "success_percent": p, "snapshot_date": "2026-12-02"}}
                for k, n, p in (("anthropic:claude-5-opus", "Claude Opus 5", 98.3), ("anthropic:claude-5.5-haiku", "Claude Haiku 5.5", 99.9), ("anthropic:claude-5-embedding", "x", 50.0))]
    got = PE.records(observed)
    assert {"eco/claude", "eco/claude-code"} <= set(got) and [(r.metric, r.value, r.tier, r.date) for r in got["eco/claude"] if r.metric == "reliability"] == [("reliability", 0.991, 2, "2026-12-02")]      # median of 98.3 and 99.9; the embedding model never counts
    rel = next(r for r in got["eco/claude"] if r.metric == "reliability")
    assert "estimate, not a measurement of the product" in rel.rationale and "median of 2" in rel.method
    p = profile()
    cell = scoring.score_candidates([mk("eco/claude", q=None, rel=None)], p, prefs(p, weight_overrides={"reliability": 10}), evidence_store=got, today=TODAY)[0][0].evidence["reliability"]
    assert cell.raw_value == 0.991 and cell.used_in_ranking and cell.status == "estimated"
    empty = PE.records([])                                                               # no measured data: only the owner-supplied table remains
    assert not any(r.metric == "reliability" for prod, rows in empty.items() if prod != "eco/perplexity" for r in rows) and {"eco/claude", "eco/chatgpt", "eco/gemini", "eco/deepseek", "eco/grok"} <= set(empty)


def test_a_product_that_officially_lists_its_models_gets_exactly_those_and_a_context_range():
    from app.services.model_intel import product_evidence as PE
    from app.services import model_metrics as M
    listed = PE.EXPLICIT["eco/perplexity"]
    observed = [{"source_id": A.SOURCE_ID, "canonical_key": k, "match_status": "matched", "observation": {"name": n, "category": "language", "success_percent": p, "snapshot_date": "2026-12-02"}}
                for k, n, p in (("openai:gpt-6.2-sol", "GPT-6.2 Sol", 99.0), ("zhipu:glm-5.3", "GLM-5.3", 98.6), ("openai:gpt-5.5", "not listed", 10.0))]
    got = PE.records(observed)["eco/perplexity"]
    assert not [r for r in got if r.source.startswith("APIMODELS")]       # audit rule: a multi-developer product gets no figure aggregated from the models it lists
    assert "eco/github-copilot" not in PE.records(observed) and "eco/groq" not in PE.records(observed)
    m = {"context_window": {"status": "unavailable"}}
    M.product_context(m, [{"context_window": 500000}, {"context_window": 1050000}, {"context_window": None}])
    assert m["context_window"]["status"] == "estimated" and m["context_window"]["value"] == 500000 and m["context_window"]["use"] == "display_only"
    assert "openai:gpt-6.2-sol" in listed


# ── owner-supplied instruction following and safety: used by the unchanged cells ─────────
def test_safety_reaches_the_risk_cell_and_instruction_following_the_quality_cell_for_its_scopes_only():
    from app.services.model_intel import snippet_metrics as SM
    store = SM.product_records()
    p = profile("Summarise this article in three bullet points.")
    s = scoring.score_candidates([mk("eco/grok", q=None, rel=None, risk=None)], p, prefs(p, weight_overrides={"risk": 10, "quality": 10}), evidence_store=store, today=date(2026, 12, 3))[0][0]
    assert p.task_type == "summarization"
    assert s.evidence["risk"].used_in_ranking and abs(s.utilities["risk"] - 0.782) < 1e-9                      # exposure 1 - 0.782, inverted by the existing cell
    assert s.evidence["quality"].used_in_ranking and abs(s.utilities["quality"] - 0.833) < 1e-9
    c = profile("Write a Python function that sorts a list of records.")
    coding = scoring.score_candidates([mk("eco/grok", q=None, rel=None, risk=None)], c, prefs(c, weight_overrides={"quality": 10}), evidence_store=store, today=date(2026, 12, 3))[0][0]
    assert coding.evidence["quality"].raw_value is None or coding.evidence["quality"].raw_value != 0.833     # coding keeps its own task benchmark; IFBench is not given to it
    deepseek = scoring.score_candidates([mk("eco/deepseek", q=None, rel=None, risk=None)], p, prefs(p, weight_overrides={"risk": 10}), evidence_store=store, today=date(2026, 12, 3))[0][0]
    assert abs(deepseek.utilities["risk"] - 0.546) < 1e-9 and deepseek.utilities["risk"] < s.utilities["risk"]
    single = SM.model_records({"openai:gpt-6.2-astra": ["openai/gpt-6.2-astra", "openai/gpt-6.2-astra:batch", "gpt-6.2-astra"], "google:gemini-4-carbon": ["google/gemini-4-carbon"]})
    assert set(single) == {"openai/gpt-6.2-astra", "gpt-6.2-astra", "google/gemini-4-carbon"} and single["google/gemini-4-carbon"][0].value == round(1 - 0.801, 6)


def test_other_models_of_the_five_developers_carry_the_developers_figure_as_a_labelled_proxy_and_never_across_developers():
    from app.services.model_intel import snippet_metrics as SM
    got = SM.model_records({"anthropic:claude-4.5-haiku": ["anthropic/claude-haiku-4.5", "anthropic/claude-haiku-4.5:batch"], "openai:gpt-oss-120b": ["openai/gpt-oss-120b"],
                            "meta:llama-3.3-70b": ["meta/llama"], "google:gemini-4-carbon": ["google/gemini-4-carbon"], "anthropic:claude-3-embedding": ["x/claude-embed"]},
                           {"anthropic:claude-4.5-haiku", "openai:gpt-oss-120b", "google:gemini-4-carbon"})
    assert set(got) == {"anthropic/claude-haiku-4.5", "google/gemini-4-carbon"}                                # no variant id, no other developer, no non-chat or non-chat-family model
    haiku = got["anthropic/claude-haiku-4.5"]
    assert [r.value for r in haiku if r.metric == "risk"] == [round(1 - 0.8065, 6)] and {r.scope for r in haiku if r.metric == "quality"} == set(SM.load()["instruction_following_scopes"])
    assert all("proxy" in r.rationale and r.tier == 2 for r in haiku)
    carbon = got["google/gemini-4-carbon"]
    assert [r.value for r in carbon if r.metric == "risk"] == [round(1 - 0.801, 6)] and "itself" in next(r for r in carbon if r.metric == "risk").rationale     # its own exact figure, not the proxy
    assert SM.estimate_for("eco/perplexity") == {} and SM.display("eco/perplexity") == {}        # no IFBench or safety is published for Perplexity: nothing is borrowed
    assert SM.estimate_for("eco/groq") == {}      # half of Groq's models have no developer figure

"""The shared metric record and the per-decision fallback plan. Hermetic: no network, no database."""
import os
os.environ.setdefault("JWT_SECRET", "unit-test-only-secret-do-not-use-in-production")

from datetime import date
from types import SimpleNamespace as NS

import pytest
from fastapi.testclient import TestClient

from app.data.approved_ecosystem import approved_models
from app.services import fallback_plan, model_metrics as MM
from app.services.routing_engine import pipeline, scoring
from app.services.routing_engine.evidence import T2, EvidenceRecord
from app.services.routing_engine.observed import ObservedStats

TODAY = date(2026, 12, 1)


@pytest.fixture(autouse=True)
def _shipped_pool(monkeypatch, _pool_source):
    """The pool the application actually lists by default (the shared fixture would otherwise select the legacy live pool)."""
    from app.core.config import settings
    monkeypatch.setattr(settings, "POOL_SOURCE", "approved")


def price(source="openrouter", inp=2.0, out=10.0, day="2026-11-30", kind="standard", route="dev/m", **kw):
    return {"source": source, "label": f"{source} list", "route_id": route, "route_kind": kind, "input_per_million": inp, "output_per_million": out,
            "cache_read_per_million": kw.pop("cache", None), "retrieved_at": day, "note": kw.pop("note", None), "basis": None}


def entry(prices=(), benchmarks=(), speeds=(), aa="exact", ids=("dev/m",), **kw):
    return {"model_ids": [{"id": i, "provider": "P"} for i in ids], "prices": list(prices), "benchmarks": list(benchmarks), "speeds": list(speeds), "aa_match": aa,
            "context_window": kw.get("context"), "max_output_tokens": None}


def bench(metric="artificial_analysis_intelligence_index", value=46.0):
    return {"metric": metric, "value": value, "source": "Artificial Analysis", "retrieved_at": "2026-11-30"}


def speed(metric, value):
    return {"metric": metric, "value": value, "unit": "x", "retrieved_at": "2026-11-30"}


def metrics(e, **kw):
    return MM.for_api_model(e, today=TODAY, **kw)["metrics"]


# ── pricing ──────────────────────────────────────────────────────────────────
def test_per_million_prices_are_shown_per_1k_with_input_and_output_separate():
    m = metrics(entry([price(inp=2.0, out=10.0, cache=0.2)]))
    assert (m["price_input"]["value"], m["price_output"]["value"], m["price_cached"]["value"]) == (0.002, 0.01, 0.0002)
    assert (m["price_input"]["display"], m["price_output"]["display"], m["price_input"]["unit"]) == ("$0.002 / 1K", "$0.01 / 1K", "USD per 1K tokens")
    assert "$2 per 1M" in m["price_input"]["note"] and m["price_input"]["verified_at"] == "2026-11-30"


def test_unknown_zero_and_batch_prices_never_become_the_price():
    assert metrics(entry([]))["price_input"]["status"] == "unavailable"
    zero = metrics(entry([price(inp=0.0, out=0.0, note="Listed at zero")]))
    assert zero["price_input"]["value"] is None and "zero" in zero["price_input"]["note"].lower()
    assert metrics(entry([price(kind="batch")]))["price_input"]["status"] == "unavailable"


def test_every_provider_offering_keeps_its_own_price_and_the_headline_prefers_current_then_the_developer():
    offers = [price("openrouter", 2, 10), price("artificial_analysis", 3, 12, route=None), price("curated", 1, 4, day="2025-08-01", route="m")]
    record = MM.for_api_model(entry(offers), today=TODAY)
    assert sorted(o["input_per_1k"] for o in record["offerings"]) == [0.001, 0.002, 0.003]
    assert record["metrics"]["price_input"]["value"] == 0.002                                  # the developer's list is out of date
    fresh = metrics(entry([price("openrouter", 2, 10), price("official_docs", 5, 15, route="m")]))
    assert fresh["price_input"]["value"] == 0.005
    old = metrics(entry([price(day="2026-01-01")]))
    assert (old["price_input"]["status"], old["price_input"]["freshness"]) == ("stale", "stale")


def test_a_reference_price_says_it_is_a_reference():
    m = metrics(entry([price("artificial_analysis", route=None)]))
    assert m["price_input"]["status"] == "reference" and "not necessarily what your provider charges" in m["price_input"]["note"]


# ── the six metrics, and nothing else ────────────────────────────────────────
def test_the_record_holds_exactly_the_six_approved_dimensions():
    record = MM.for_api_model(entry([price()], [bench()], [speed("mean_output_tokens_per_second", 90.0), speed(N.END_TO_END_METRIC, 6.5)]), today=TODAY)
    assert [d["key"] for d in record["dimensions"]] == ["task_success", "operational_success", "cost", "context_window", "capabilities", "behaviour"]
    assert set(record["metrics"]) == set(MM.ORDER) == {k for d in record["dimensions"] for k in d["keys"]}
    text = str(record)
    assert not any(gone in text for gone in ("intelligence", "46.0", "tokens/s", "90.0", "6.5", "first_token", "cost_efficiency"))
    assert record["metrics"]["task_success"]["status"] == "unavailable"           # a general index is not a task success rate


def test_free_paid_and_unknown_come_only_from_listed_prices():
    assert [MM.pricing_class(*x) for x in ((0, 0), (1, 2), (0, 2), (None, 2), (None, None), (-1, -1))] == ["free", "paid", "paid", "unknown", "unknown", "unknown"]
    assert MM.pricing_class(0, 0, "artificial_analysis") == "unknown"              # a reference is not an offering
    record = MM.for_api_model(entry([price(inp=0.0, out=0.0, kind="free", route="dev/m:free", note="Listed at zero"), price()]), today=TODAY)
    assert record["pricing_classes"] == ["free", "paid"] and len(record["offerings"]) == 2
    assert record["metrics"]["price_input"]["value"] == 0.002                     # the free route never becomes the paid route's price
    assert MM.for_api_model(entry([]), today=TODAY)["pricing_classes"] == ["unknown"]


def test_capabilities_keep_three_states_and_absence_is_unknown():
    e = {**entry(), "input_modalities": ["text"], "output_modalities": ["text"], "supported_parameters": ["tools"], "capability_status": {"reasoning": "unsupported"}}
    states = {x["label"]: x["state"] for x in MM.capability_states(e)}
    assert (states["Text input"], states["Tool calling"], states["Reasoning"], states["Image input"], states["Structured output"]) == (
        "supported", "supported", "unsupported", "unknown", "unknown")
    assert metrics(e)["capabilities"]["use"] == "display_only" and metrics({**e, "routing_candidate": True})["capabilities"]["use"] == "eligibility"


def test_context_window_is_never_the_maximum_output():
    assert metrics({**entry(), "max_output_tokens": 64000})["context_window"]["status"] == "unavailable"
    assert metrics(entry(context=200000))["context_window"]["value"] == 200000


# ── telemetry and evidence records ───────────────────────────────────────────
def test_measured_telemetry_supplies_operational_success_only_with_enough_samples():
    stats = lambda n: {"dev/m": ObservedStats(model_id="dev/m", samples=n, successes=n, latency_p50_seconds=2.5)}
    got = metrics(entry(), observed=stats(8))["operational_success"]
    assert (got["status"], got["use"], got["source"]) == ("measured", "rankable", "AI Compass telemetry") and 0 < got["value"] < 1
    assert metrics(entry(), observed=stats(4))["operational_success"]["status"] == "unavailable"


def test_missing_evidence_is_unknown_never_0_or_100():
    m = metrics(entry([price()], [bench()]))
    for key in ("task_success", "operational_success", "instruction_following", "safety"):
        assert (m[key]["status"], m[key]["use"], m[key]["value"]) == ("unavailable", "unavailable", None) and m[key]["note"], key
    assert "does not mean" in m["safety"]["note"]


def quality(scope="coding", value=0.7, day="2026-11-01", **kw):
    return EvidenceRecord(metric="quality", value=value, unit="0-1", source="Bench", tier=T2, model_id="dev/m", date=day, scope=scope, kind="benchmark", **kw)


def test_task_success_lists_each_task_separately_and_marks_old_results():
    got = metrics(entry(), store={"dev/m": [quality(), quality("math", 1.0, "2026-01-01")]})["task_success"]
    assert [(r["scope"], r["value"], r["use"]) for r in got["results"]] == [("coding", 0.7, "rankable"), ("math", 1.0, "stale")]
    assert got["value"] is None and got["use"] == "rankable"                      # never combined into one number
    only = {"scope": "coding", "value": 0.9, "display": "90.0%", "use": "display_only", "source": "Bench", "url": None, "verified_at": "2026-11-01", "note": "why", "setting": "max", "sample_size": 30}
    shown = metrics({**entry(), "task_results": [only]})["task_success"]
    assert (shown["status"], shown["use"], len(shown["results"])) == ("reference", "display_only", 1)


def test_a_sourced_evidence_record_shows_here_and_is_the_one_the_engine_ranks_with():
    from tests.engine_helpers import prefs, profile
    rec = EvidenceRecord(metric="risk", value=0.2, unit="exposure 0-1", source="Safety study", tier=T2, model_id="eco/claude", date="2026-11-01", url="https://example.org/study")
    claude = next(m for m in approved_models() if m.model_id == "eco/claude")
    shown = MM.for_product(claude, store={"eco/claude": [rec]}, today=TODAY)["metrics"]["safety"]
    assert (shown["status"], shown["use"], shown["source"], shown["url"]) == ("documented", "rankable", "Safety study", "https://example.org/study")
    rows, _ = scoring.score_candidates([claude], profile(), prefs(profile()), evidence_store={"eco/claude": [rec]}, today=TODAY)
    assert rows[0].utilities["risk"] == 0.8


# ── approved products ────────────────────────────────────────────────────────
def test_every_approved_product_has_a_complete_record_with_a_reason_for_every_gap():
    for m in approved_models():
        record = MM.for_product(m, today=TODAY)
        assert list(record["metrics"]) == list(MM.ORDER)
        for key, got in record["metrics"].items():
            if got["status"] in ("unavailable", "not_applicable"):
                assert got["value"] is None and got["note"], (m.model_id, key)
        assert record["metrics"]["price_input"]["status"] == "not_applicable"


def test_the_model_list_api_carries_the_record_for_every_entry(monkeypatch):
    from app.main import app
    body = TestClient(app).get("/api/v1/models").json()
    assert body and all(set(e["metrics"]["metrics"]) == set(MM.ORDER) for e in body)


# ── no standing priority; fallbacks belong to a decision ─────────────────────
def decide(query, **kw):
    return pipeline.run(pipeline.PipelineRequest(query=query, **kw), saved_weights=None, user_id=None, observed_loader=lambda i: {}, learning_loader=lambda *a: {})


def test_fallbacks_differ_by_query_and_come_from_that_decisions_ranking():
    plans = {}
    for q in ("Write a Python function that parses a CSV file", "Generate a logo image for my bakery", "Create a short video of a city at night"):
        res = decide(q)
        plan = fallback_plan.build(res.candidates, res.selection)
        ids = [i["model_id"] for i in plan["items"]]
        assert ids == [c.model_id for c in res.candidates if c.model_id != res.selection.selected_model_id][:5] and res.selection.selected_model_id not in ids
        plans[q] = tuple(ids)
    assert len(set(plans.values())) == 3


def test_equal_candidates_share_a_position_and_say_the_order_is_not_a_preference():
    res = decide("Generate a logo image for my bakery")
    assert res.selection.decision_status == "indistinguishable"
    plan = fallback_plan.build(res.candidates, res.selection)
    tied = [i for i in plan["items"] if i["tied_with_selected"]]
    assert tied and {i["position"] for i in tied} == {1} and all(i["tied"] and "equally supported" in i["reason"] for i in tied)
    assert "says nothing about which is better" in plan["note"]


def test_hard_constraints_remove_a_model_from_the_fallbacks():
    base = decide("Write a Python function that parses a CSV file")
    first = fallback_plan.build(base.candidates, base.selection)["items"][0]
    res = decide("Write a Python function that parses a CSV file", excluded_model_ids=[first["model_id"]])
    assert first["model_id"] not in [i["model_id"] for i in fallback_plan.build(res.candidates, res.selection)["items"]]


def row(i, score, feedback=0.0):
    return NS(model_id=i, model_name=i, provider="p", robust_score=score, learning_adjustment=feedback, score_weights={"preference_alignment": 1.0}, evidence_gaps=[], executable=False)


def test_positions_follow_the_scores_not_the_names():
    for names in (("claude", "gpt", "zeta"), ("zeta", "claude", "gpt")):
        rows = [row(names[0], 0.9), row(names[1], 0.7), row(names[2], 0.4)]
        plan = fallback_plan.build(rows, NS(selected_model_id=names[0], decision_status="recommended"))
        assert [(i["model_id"], i["position"], i["tied"]) for i in plan["items"]] == [(names[1], 1, False), (names[2], 2, False)]


def test_equal_scores_never_get_one_two_three():
    rows = [row("claude", 0.9), row("gpt", 0.9), row("zeta", 0.9), row("last", 0.1)]
    got = fallback_plan.positions(rows)
    assert [(got[i]["position"], got[i]["tied"]) for i in ("claude", "gpt", "zeta", "last")] == [(1, True), (1, True), (1, True), (4, False)]


def test_no_candidate_means_no_fallback():
    assert fallback_plan.build([], NS(selected_model_id=None, decision_status="no_eligible_candidates"))["items"] == []


def test_a_stored_decision_keeps_its_own_fallbacks():
    res = decide("Write a Python function that parses a CSV file")
    saved = fallback_plan.build(res.candidates, res.selection)
    frozen = [dict(i) for i in saved["items"]]
    res.candidates[1].robust_score = 0.0                    # the live objects change afterwards
    assert saved["items"] == frozen


# ── the source's published end-to-end figure ────────────────────────────────
from app.services.model_intel import normalize as N, observations as O
from app.core.config import settings as SETTINGS


def aa_row(value):
    return {"id": "x", "name": "M", "model_creator": {"id": "c", "name": "OpenAI"}, "performance": {N.END_TO_END_SOURCE_KEY: value}}


def test_the_published_end_to_end_figure_is_ingested_and_zero_or_null_is_not():
    got = [b for b in N.extract(aa_row(6.5)).benchmarks if b.metric.metric_key == N.END_TO_END_METRIC]
    assert [(b.value, b.metric.unit, b.metric.higher_is_better) for b in got] == [(6.5, "seconds", False)]
    for empty in (None, 0, -1):
        assert not N.extract(aa_row(empty)).benchmarks
    assert O.from_artificial_analysis([aa_row(6.5)], {}, {})[0]["observation"]["performance"][N.END_TO_END_SOURCE_KEY] == 6.5


@pytest.fixture
def two_voices(monkeypatch):
    """Two verified registry candidates with different speed figures at their source."""
    from app.services.routing_engine import registry_discovery as RD
    from tests.test_registry_pipeline import cap, lang, view
    monkeypatch.setattr(SETTINGS, "POOL_SOURCE", "registry")
    monkeypatch.setattr(SETTINGS, "REGISTRY_EVIDENCE_BRIDGE_ENABLED", True)
    monkeypatch.setattr(SETTINGS, "REGISTRY_INTELLIGENCE_ENABLED", False)
    views = [view("a:one", "Alpha Voice", "alpha-1", "Zeta"), view("b:two", "Beta Voice", "beta-1", "Acme")]

    def go(alpha, beta, **kw):
        class Store:
            def capability_rows(self): return [cap(k, "text-to-speech", "provider_documented") for k in ("a:one", "b:two")]
            def language_rows(self): return [lang(k, "text-to-speech", "hi") for k in ("a:one", "b:two")]
            def current_benchmarks(self):
                return [{"canonical_key": k, "metric_key": metric, "value": v, "source_id": "artificial_analysis", "retrieved_at": date.today().isoformat(), "unit": "seconds",
                         "attribution": "Data: Artificial Analysis"} for k, v0 in (("a:one", alpha), ("b:two", beta))
                        for metric, v in ((N.END_TO_END_METRIC, v0), ("aa_time_to_first_token", v0 / 10), ("aa_output_tokens_per_second", 500 / v0))]
        monkeypatch.setattr(RD, "snapshot", lambda loader=None: RD.build_snapshot(Store(), views, 7))
        return pipeline.run(pipeline.PipelineRequest(query="Convert this Hindi text to speech", **kw), saved_weights=None, user_id=None,
                            observed_loader=lambda i: {}, learning_loader=lambda *a: {}, usage_loader=lambda i: {})
    return go


def test_source_speed_figures_never_become_latency_or_move_the_ranking(two_voices):
    first = two_voices(2.0, 20.0, weight_overrides={"latency": 10})
    swapped = two_voices(20.0, 2.0, weight_overrides={"latency": 10})
    for res in (first, swapped):
        assert all((c.utilities["latency"], c.evidence["latency"].status) == (None, "unknown") for c in res.candidates)
        assert res.selection.decision_status == "insufficient_evidence"
    assert [c.model_id for c in first.candidates] == [c.model_id for c in swapped.candidates]


def test_measured_telemetry_does_rank_latency_and_moves_the_suggestion(two_voices, monkeypatch):
    def run_with(alpha, beta):
        from app.services.routing_engine import registry_discovery as RD
        two_voices(5.0, 5.0)                                       # installs the registry snapshot
        stats = {k: ObservedStats(model_id=k, samples=9, successes=9, latency_p50_seconds=v) for k, v in (("alpha-1", alpha), ("beta-1", beta))}
        return pipeline.run(pipeline.PipelineRequest(query="Convert this Hindi text to speech", weight_overrides={"latency": 10}), saved_weights=None, user_id=None,
                            observed_loader=lambda i: stats, learning_loader=lambda *a: {}, usage_loader=lambda i: {})
    first, swapped = run_with(1.0, 20.0), run_with(20.0, 1.0)
    assert (first.selection.selected_model_id, swapped.selection.selected_model_id) == ("alpha-1", "beta-1")
    assert fallback_plan.build(first.candidates, first.selection)["items"][0]["model_id"] == "beta-1"
    assert first.candidates[0].evidence["latency"].status == "measured"


def test_without_a_latency_priority_the_order_ignores_speed_entirely(two_voices):
    res = two_voices(2.0, 20.0)
    assert res.selection.decision_status == "indistinguishable"


# ── what a route query says about each cell ─────────────────────────────────
from app.services import evidence_labels as EL


def test_access_class_utility_is_never_labelled_as_a_price():
    res = decide("Write a Python function that parses a CSV file", weight_overrides={"cost": 10})
    engine = EL.annotate(res.model_dump())
    cells = [c["evidence"]["cost"] for c in engine["candidates"]]
    kinds = {c["basis"]["kind"] for c in cells}
    assert "access_class" in kinds and kinds <= {"access_class", "none"}
    shown = next(c for c in cells if c["basis"]["kind"] == "access_class")
    assert shown["basis"]["label"] == "Access-class utility" and "not a price" in shown["basis"]["explanation"] and shown["use"]["state"] == "ranks"


def test_the_four_cost_kinds_and_four_use_states_are_distinct():
    kinds = [EL.cost_basis(c)["kind"] for c in ({"method": "access_class_v1: x"}, {"method": "request_cost_v1: x"}, {"method": "measured_usage_cost_v1: x"}, {})]
    assert kinds == ["access_class", "estimated_request_cost", "estimated_from_measured_usage", "none"]
    states = [EL.use_state(c)["state"] for c in ({"utility": 0.5, "used_in_ranking": True}, {"utility": 0.5}, {"utility": None, "raw_value": 3.0}, {})]
    assert states == ["ranks", "rankable", "display_only", "unknown"]
    assert "demoted" in EL.use_state({"utility": 0.5, "freshness": "stale"})["label"]


def test_annotating_changes_no_value_or_order():
    res = decide("Write a Python function that parses a CSV file")
    before = res.model_dump()
    after = EL.annotate(res.model_dump())
    strip = lambda e: [(c["model_id"], c["robust_score"], c["utilities"], {d: {k: v for k, v in cell.items() if k not in ("use", "basis")} for d, cell in c["evidence"].items()}) for c in e["candidates"]]
    assert strip(before) == strip(after)


# ── relayed benchmarks are not a second observation ─────────────────────────
def test_a_relayed_index_is_not_counted_beside_the_direct_one_and_never_ranks():
    from app.services.catalog.state import OfferingRecord
    from app.services.model_intel import bridge, discovery_view as V
    from tests.test_discovery import AA_ROWS, CATALOG, aa_observations, aa_row, build, model, offering, stored
    relayed = offering("openai:m-9", "OpenRouter", "openai/m-9", facts={"benchmarks": {"intelligence_index": 50.0}})
    direct = build([model("openai:m-9", "M 9")], [relayed], stored(aa_observations([aa_row("a1", "M 9")], CATALOG)))[0]
    names = [b["metric"] for b in direct["benchmarks"]]
    assert names.count("artificial_analysis_intelligence_index") == 1 and all(b["source"] == "Artificial Analysis" for b in direct["benchmarks"])
    more = offering("openai:m-9", "OpenRouter", "openai/m-9", facts={"benchmarks": {"intelligence_index": 50.0, "coding_index": 40.0}})
    both = build([model("openai:m-9", "M 9")], [more], stored(aa_observations([aa_row("a1", "M 9")], CATALOG)))[0]
    assert sorted((b["metric"], "relayed" in b["source"]) for b in both["benchmarks"]) == [("artificial_analysis_coding_index", True), ("artificial_analysis_intelligence_index", False)]
    only_relay = build([model("openai:m-9", "M 9")], [relayed])[0]
    assert [b["source"] for b in only_relay["benchmarks"]] == ["Artificial Analysis, relayed by OpenRouter"] and "artificial_analysis" not in only_relay["sources"]
    assert bridge.to_records([], {"openai:m-9": ["openai/m-9"]}) == {}                       # the relay is never stored as a registry benchmark


def test_no_artificial_analysis_index_can_rank_as_documented_today():
    from app.services.model_intel import aa_benchmarks as AAB, bridge
    for key, d in AAB.DEFINITIONS.items():
        assert (d["scale_min"], d["scale_max"], d["task_scopes"]) == (None, None, []), key
        row = {"canonical_key": "k", "metric_key": key, "value": 40.0, "scale_min": d["scale_min"], "scale_max": d["scale_max"], "task_scopes": d["task_scopes"], "source_id": "artificial_analysis", "retrieved_at": None}
        assert bridge.to_records([row], {"k": ["m"]}) == {}, key


# ── unregistered OpenRouter namespaces ──────────────────────────────────────
def test_unregistered_namespaces_are_inspectable_and_never_become_catalogue_models():
    from app.services.catalog.sources import OpenRouterSource
    from app.services.catalog.state import CatalogState, DeveloperRecord, SourceState
    from app.services.model_intel import discovery_view as V
    rows = [{"id": "unknownlab/model-x", "name": "UnknownLab: X", "context_length": 1000, "pricing": {"prompt": "0.000001", "completion": "0.000002"}},
            {"id": "other/y", "name": "Y", "pricing": {"prompt": "-1", "completion": "-1"}}]
    res = OpenRouterSource().parse(rows, {"openai": DeveloperRecord(slug="openai", name="OpenAI", openrouter_prefixes=["openai"])})
    assert res.observations == [] and res.unregistered == {"unknownlab": 1, "other": 1} and len(res.unlinked) == 2
    state = CatalogState()
    state.sources["openrouter"] = SourceState("openrouter", unlinked=res.unlinked)
    obs = [{**r, "first_seen_at": "2026-12-01", "last_seen_at": "2026-12-01"} for r in O.from_openrouter(state)]
    assert [(o["canonical_key"], o["match_status"]) for o in obs] == [(None, "unmatched"), (None, "unmatched")]
    entries = V.build([], {}, obs, routable={"unknownlab:model-x"}, adapter_providers={"openrouter"}, configured=lambda p: True)
    assert [(e["kind"], e["executable"], e["execution_verified"], e["routing_candidate"]) for e in entries] == [("or_listing", False, False, False)] * 2
    assert V.query(entries)["total"] == 0 and V.query(entries, source="unmatched_openrouter")["total"] == 2
    assert [e["prices"] for e in entries if e["name"] == "Y"] == [[]]                     # a dynamic price stays unknown


def test_execution_is_verified_only_by_a_successful_run():
    from tests.test_discovery import build, model, offering
    off = [offering("openai:a", "OpenRouter", "openai/a")]
    without = build([model("openai:a", "A")], off, configured=lambda p: True)[0]
    assert (without["executable"], without["execution_verified"]) == (True, False)
    from app.services.model_intel import discovery_view as V
    ran = V.build([model("openai:a", "A")], {o.offering_key: o for o in off}, [], routable=set(), adapter_providers={"openrouter"}, configured=lambda p: True,
                  verified={("openrouter", "openai/a")})[0]
    assert ran["execution_verified"] is True

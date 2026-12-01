"""Artificial Analysis prices: which model a price may attach to, and how a price change moves the suggestion. Hermetic: no network, no database."""
import os
os.environ.setdefault("JWT_SECRET", "unit-test-only-secret-do-not-use-in-production")

import pytest

from app.core.config import settings
from app.services.model_intel import bridge, normalize as N
from app.services.routing_engine import pipeline, registry_discovery as RD, requirements, understanding
from app.services.routing_engine.pipeline import PipelineRequest
from tests.test_registry_pipeline import cap, lang, view

SLUGS = {"openai": "openai"}


def fact(name, inp=2.0, out=10.0, creator="OpenAI", cache=None):
    price = None if inp is None and out is None else N.PriceFact("USD", inp, out, cache, None)
    return N.AAModelFacts(external_id=name, slug=None, name=name, creator_id="c", creator_name=creator, openrouter_api_id=None, release_date=None, price=price)


def entry(key, name, developer="openai"):
    return N.CatalogEntry(key, developer, name, ())


def families(facts, catalog):
    return N.family_prices(facts, catalog, SLUGS, N.match_all(facts, catalog, SLUGS))


# ── which catalogue model a price may attach to ──────────────────────────────
def test_one_price_across_every_reasoning_setting_attaches_the_price_and_nothing_else():
    rows = [fact("M 9 (Low)"), fact("M 9 (High)"), fact("M 9 (Max, Default Fallback)"), fact("M 9 (Non-reasoning)")]
    catalog = [entry("openai:m-9", "OpenAI: M 9")]
    out = families(rows, catalog)
    assert (out["openai:m-9"].price.input_price, out["openai:m-9"].price.output_price, len(out["openai:m-9"].variants)) == (2.0, 10.0, 4)
    assert all(m.status == "candidate" and m.canonical_key is None for m in N.match_all(rows, catalog, SLUGS).values())    # benchmarks stay unattached


@pytest.mark.parametrize("rows", [
    [fact("M 9 (Low)"), fact("M 9 (High)", 3.0, 10.0)],              # settings priced differently
    [fact("M 9 (Low)"), fact("M 9 (High)", None, None)],             # one setting unpriced
    [fact("M 9 (Low)", 0, 0), fact("M 9 (High)", 0, 0)],             # zero is not treated as free
    [fact("M 9 (June '24)"), fact("M 9 (Oct '24)")],                 # dated releases may be different models
    [fact("M 9 (Low)"), fact("M 9 (64k context)")],                  # not a reasoning setting
    [fact("M 9 (Low)", creator="Unknown Lab")],                      # unknown developer
])
def test_a_family_price_is_refused_when_anything_is_uncertain(rows):
    assert families(rows, [entry("openai:m-9", "M 9")]) == {}


def test_two_catalogue_records_with_the_name_are_ambiguous_and_get_nothing():
    assert families([fact("M 9 (Low)"), fact("M 9 (High)")], [entry("openai:m-9", "M 9"), entry("openai:9-m", "OpenAI: M 9")]) == {}


def test_a_different_model_name_is_not_joined():
    assert families([fact("M 9 Pro (Low)")], [entry("openai:m-9", "M 9")]) == {}


def test_cache_prices_attach_only_when_they_also_agree():
    out = families([fact("M 9 (Low)", cache=0.1), fact("M 9 (High)", cache=0.2)], [entry("openai:m-9", "M 9")])
    assert out["openai:m-9"].price.cache_read_price is None


def test_a_row_that_is_matched_itself_keeps_its_own_price():
    rows = [fact("M 9"), fact("M 9 (Low)", 99.0, 99.0)]
    assert families(rows, [entry("openai:m-9", "M 9")]) == {}


# ── a price change moves the suggestion ──────────────────────────────────────
class Store:
    """A registry with two verified candidates whose only difference is their recorded price."""

    def __init__(self, prices):
        self.prices = prices

    def capability_rows(self):
        return [cap("a:one", "text-to-speech", "provider_documented"), cap("b:two", "text-to-speech", "provider_documented")]

    def language_rows(self):
        return [lang("a:one", "text-to-speech", "hi"), lang("b:two", "text-to-speech", "hi")]

    def current_benchmarks(self):
        return []

    def current_prices(self):
        return [{"canonical_key": k, "source": "artificial_analysis", "unit": "per_million_tokens", "currency": "USD", "input_price": i, "output_price": o,
                 "valid_from": "2026-11-26", "verified_at": "2026-11-30", "valid_to": None, "url": "https://artificialanalysis.ai", "attribution": "Data: Artificial Analysis", "note": None}
                for k, (i, o) in self.prices.items()]


USE = {"samples": 8, "input_tokens": 1000.0, "output_tokens": 500.0, "last_at": "2026-11-30", "window_days": 30}
MEASURED = {"alpha-1": USE, "beta-1": USE}

@pytest.fixture
def route(monkeypatch):
    monkeypatch.setattr(settings, "POOL_SOURCE", "registry")
    monkeypatch.setattr(settings, "REGISTRY_EVIDENCE_BRIDGE_ENABLED", True)
    monkeypatch.setattr(settings, "REGISTRY_INTELLIGENCE_ENABLED", False)
    views = [view("a:one", "Alpha Voice", "alpha-1", "Zeta"), view("b:two", "Beta Voice", "beta-1", "Acme")]

    def go(prices, weights=None, query="Convert this Hindi text to speech", usage=MEASURED):
        monkeypatch.setattr(RD, "snapshot", lambda loader=None: RD.build_snapshot(Store(prices), views, 7))
        return pipeline.run(PipelineRequest(query=query, weight_overrides=weights), saved_weights=None, user_id=None,
                            observed_loader=lambda ids: {}, learning_loader=lambda *a: {}, usage_loader=lambda ids: usage)
    return go


COST = {"cost": 10}
CHEAP_ALPHA = {"a:one": (1.0, 2.0), "b:two": (4.0, 20.0)}
CHEAP_BETA = {"a:one": (8.0, 40.0), "b:two": (4.0, 20.0)}


def test_the_cheaper_model_is_suggested_when_cost_is_prioritised(route):
    res = route(CHEAP_ALPHA, COST)
    assert res.selection.selected_model_id == "alpha-1"
    top = res.candidates[0]
    assert set(top.score_weights) == {"preference_alignment", "cost"} and top.score_weights["preference_alignment"] == pytest.approx(0.55)
    assert top.evidence["cost"].status == "estimated" and top.evidence["cost"].sample_size == 8 and top.evidence["cost"].used_in_ranking and top.utilities["cost"] > res.candidates[1].utilities["cost"]


def test_raising_that_price_changes_the_suggestion_and_lowering_it_changes_it_back(route):
    before, raised, lowered = route(CHEAP_ALPHA, COST), route(CHEAP_BETA, COST), route(CHEAP_ALPHA, COST)
    assert [r.selection.selected_model_id for r in (before, raised, lowered)] == ["alpha-1", "beta-1", "alpha-1"]
    score = lambda r, i: next(c for c in r.candidates if c.model_id == i).robust_score
    assert score(raised, "alpha-1") < score(before, "alpha-1") and score(raised, "beta-1") == score(before, "beta-1")      # only the changed model moves


def test_a_price_change_changes_the_decision_fingerprint(route):
    a, b, again = route(CHEAP_ALPHA, COST), route(CHEAP_BETA, COST), route(CHEAP_ALPHA, COST)
    assert a.provenance["fingerprint"] != b.provenance["fingerprint"]
    assert a.provenance["fingerprint"] == again.provenance["fingerprint"]


def test_when_cost_is_not_prioritised_prices_are_shown_but_do_not_rank(route):
    a, b = route(CHEAP_ALPHA), route(CHEAP_BETA)
    assert [c.model_id for c in a.candidates] == [c.model_id for c in b.candidates]
    assert a.selection.decision_status == b.selection.decision_status == "indistinguishable"
    assert all(not c.evidence["cost"].used_in_ranking and c.evidence["cost"].utility is not None for c in a.candidates)


def test_asking_for_something_cheap_in_the_query_counts_as_prioritising_cost(route):
    res = route(CHEAP_BETA, query="Convert this Hindi text to speech cheaply")
    assert res.selection.selected_model_id == "beta-1" and "cost" in res.candidates[0].score_weights


def test_an_unpriced_rival_is_never_assumed_cheaper_or_free(route):
    res = route({"b:two": (4.0, 20.0)}, COST)
    by = {c.model_id: c for c in res.candidates}
    assert res.selection.selected_model_id == "beta-1" and by["alpha-1"].utilities["cost"] is None and by["alpha-1"].evidence_gaps == ["cost"]
    assert res.selection.decision_status == "insufficient_evidence"                       # its unknown price could still beat the leader


def test_without_measured_token_counts_a_price_per_million_creates_no_cost_evidence(route):
    res = route(CHEAP_ALPHA, COST, usage={})
    for c in res.candidates:
        assert (c.utilities["cost"], c.evidence["cost"].status, c.estimated_cost_usd) == (None, "unknown", None)
        assert any(r["metric"] == "reference_price" and "per million tokens" in r["unit"] for r in c.references)           # shown, never ranked
    assert res.selection.decision_status == "insufficient_evidence"


def test_too_few_measured_requests_create_nothing(route):
    res = route(CHEAP_ALPHA, COST, usage={"alpha-1": {**USE, "samples": 4}, "beta-1": {**USE, "output_tokens": 0}})
    assert all(c.utilities["cost"] is None for c in res.candidates)


def test_the_cost_record_uses_the_measured_counts_and_is_dated_by_its_oldest_input():
    candidate = view("a:one", "Alpha", "alpha-1")
    candidate.registry = {"prices": Store({"a:one": (2.0, 10.0)}).current_prices()}
    record = bridge.usage_cost_records([candidate], {"alpha-1": {**USE, "last_at": "2026-11-12"}})["alpha-1"][0]
    assert record.value == pytest.approx((1000 * 2.0 + 500 * 10.0) / 1_000_000)
    assert (record.date, record.sample_size, record.metric) == ("2026-11-12", 8, "cost")
    assert record.method == bridge.USAGE_COST_METHOD and "not a billed amount" in record.rationale.lower()


def test_an_endpoint_with_its_own_list_price_gets_no_reference_based_record():
    candidate = view("a:one", "Alpha", "alpha-1")
    candidate.input_price_per_million, candidate.output_price_per_million = 1.0, 2.0
    candidate.registry = {"prices": Store({"a:one": (2.0, 10.0)}).current_prices()}
    assert bridge.usage_cost_records([candidate], {"alpha-1": USE}) == {}


def test_a_failing_usage_read_yields_no_records():
    def broken(ids):
        raise RuntimeError("down")
    assert bridge.load_usage(["x"], broken) == {}


def test_with_the_bridge_off_nothing_from_the_registry_prices_a_candidate(route, monkeypatch):
    monkeypatch.setattr(settings, "REGISTRY_EVIDENCE_BRIDGE_ENABLED", False)
    res = route(CHEAP_ALPHA, COST)
    assert all(c.utilities["cost"] is None for c in res.candidates)


# ── model pool display ───────────────────────────────────────────────────────
def test_reference_prices_sit_beside_a_models_own_price_and_skip_zero_or_partial_rows():
    from app.services.model_intel import reference_prices as P
    rows = Store({"a:one": (1.0, 2.0), "b:two": (0.0, 0.0), "c:three": (1.0, None)}).current_prices()
    found = P.current(loader=lambda: rows)
    assert list(found) == ["a:one"] and found["a:one"]["verified_at"] == "2026-11-30" and "Artificial Analysis" in found["a:one"]["source"]
    mine = view("a:one", "Alpha", "alpha-1")
    mine.input_price_per_million = 9.0
    other = view("z:none", "Zed", "z-1")
    P.attach([mine, other], found)
    assert (mine.input_price_per_million, mine.reference_pricing["input_per_million"], other.reference_pricing) == (9.0, 1.0, None)


def test_a_failed_read_leaves_the_pool_unchanged():
    from app.services.model_intel import reference_prices as P
    def broken():
        raise RuntimeError("down")
    assert P.current(loader=broken) == {}
    P.reset_cache()



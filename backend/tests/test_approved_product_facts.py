"""Official product facts: every value is quoted and linked, only two kinds reach ER-PCR (through inputs it already has), and nothing else is invented."""
from unittest.mock import patch

from app.data import product_facts
from app.data.approved_ecosystem import POOL, approved_models
from app.services import model_metrics
from app.services.routing_engine.policy import POLICY
from tests.test_approved_ecosystem import route

DATA = product_facts.load()
MODELS = {m.model_id: m for m in approved_models()}


def test_every_product_is_covered_and_every_claim_is_quoted_and_linked():
    assert set(DATA["products"]) == {e.slug for e in POOL} and DATA["retrieved"]
    for slug, entry in DATA["products"].items():
        claims = list(entry["facts"]) + [entry[k] for k in ("access_class", "data_handling") if k in entry]
        assert claims or entry["blank"], slug
        for claim in claims:
            assert claim["quote"].strip() and claim["url"].startswith("https://"), (slug, claim)
        assert all(reason.strip() for reason in entry["blank"].values()), slug


def test_verified_access_classes_reach_the_router_dated():
    classes = dict(POLICY.access_class_utility)
    for e in POOL:
        entry, model = DATA["products"][e.slug], MODELS["eco/" + e.slug]
        if "access_class" in entry:
            assert entry["access_class"]["value"] in classes
            assert model.pricing_category == entry["access_class"]["value"] and model.metric_dates["pricing"] == DATA["retrieved"]
            assert model.provider_source == entry["access_class"]["url"]
        else:                                     # unverified: the curated value stands and gets no verification date
            assert model.pricing_category == e.pricing and "pricing" not in model.metric_dates


def test_restricted_data_handling_is_set_only_where_a_statement_is_quoted():
    quoted = {"eco/" + s for s, v in DATA["products"].items() if "data_handling" in v}
    assert {i for i, m in MODELS.items() if m.data_handling_status != "unknown"} == quoted


def test_an_entry_without_a_quote_or_with_an_unknown_class_changes_nothing():
    for bad in ({"value": "free_tier_limited", "quote": "", "url": "https://x"}, {"value": "free_tier_limited", "quote": "q", "url": ""}, {"value": "cheap", "quote": "q", "url": "https://x"}):
        with patch.object(product_facts, "load", lambda: {"retrieved": "2026-12-01", "products": {"claude": {"access_class": bad, "data_handling": bad}}}):
            assert product_facts.router_inputs("claude") == {"dates": {}}


def test_a_quoted_access_class_changes_what_the_router_can_verify():
    query, weights = "Generate a logo image for my bakery", {"cost": 10}
    cost = lambda r: next(c for c in r.candidates if c.model_id == "eco/nano-banana").evidence["cost"]
    assert cost(route(query, weight_overrides=weights)).used_in_ranking
    verified = product_facts.router_inputs
    with patch.object(product_facts, "router_inputs", lambda slug: {"dates": {}} if slug == "nano-banana" else verified(slug)):
        assert cost(route(query, weight_overrides=weights)).utility is None


def test_cards_show_the_facts_and_never_invent_a_score():
    for model in MODELS.values():
        record = model_metrics.for_product(model)
        assert record["facts"] == [{**f, "retrieved": f.get("retrieved") or DATA["retrieved"]} for f in DATA["products"][model.model_id[4:]]["facts"]]
        from app.services.model_intel import snippet_metrics
        given = bool(snippet_metrics.display(model.model_id))                                   # products carrying the owner-supplied (or derived) IFBench figure
        if given:
            assert record["metrics"]["instruction_following"]["status"] == "estimated" and record["metrics"]["instruction_following"]["use"] == "rankable"
        for key in ("task_success", "operational_success", "safety") + (() if given else ("instruction_following",)):
            assert record["metrics"][key]["status"] in ("unavailable", "not_applicable") and record["metrics"][key]["value"] is None, (model.model_id, key)
        assert record["metrics"]["price_input"]["status"] == "not_applicable"

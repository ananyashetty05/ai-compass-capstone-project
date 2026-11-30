"""User familiarity: parsing, safe defaults, validation, and the routing guarantee - it may only reorder candidates whose scores are exactly equal."""
import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.data.approved_ecosystem import approved_models
from app.schemas.profile import PersistentUserProfile, RoutingPreferences, UpdatePreferencesRequest
from app.services import user_store
from app.services.routing_engine import familiarity as F
from app.services.routing_engine import pipeline
from app.services.routing_engine.pipeline import PipelineRequest

QUERIES = ["What are good habits for sleeping better?", "Fix this bug in my Python function", "Generate a photorealistic image of a lighthouse",
           "Create a pitch deck presentation for my startup", "Help me research the latest battery technology with citations",
           "Convert my script into a natural voiceover", "Which model API should I integrate into my app?", "Write a product launch email. I need the most accurate option."]


@pytest.fixture(autouse=True)
def approved_pool(monkeypatch):
    from app.core.config import settings
    monkeypatch.setattr(settings, "POOL_SOURCE", "approved")


def route(query, level=None, **kw):
    return pipeline.run(PipelineRequest(query=query, **kw), saved_weights=None, user_id=None, observed_loader=lambda i: {}, learning_loader=lambda *a: {}, familiarity=level)


def profile(**kw):
    return PersistentUserProfile(user_id="u", name="n", email="e@x.io", user_group="developer", **kw)


@pytest.mark.parametrize("value,want", [("beginner", "beginner"), (" Proficient ", "proficient"), ("INTERMEDIATE", "intermediate"), ("expert", None), ("", None), (None, None), (3, None), (["beginner"], None)])
def test_parse_accepts_only_the_three_levels(value, want):
    assert F.parse(value) == want


def test_a_profile_without_a_level_gets_the_default_marked_as_not_chosen():
    p = profile()
    assert p.familiarity == "intermediate" and p.familiarity_set is False
    with pytest.raises(ValueError):
        profile(familiarity="expert")


@pytest.mark.parametrize("stored,level,chosen", [
    ('{"quality": 0.5}', "intermediate", False),                                      # legacy row
    ('{"quality": 0.5, "familiarity": "beginner"}', "beginner", True),
    ('{"quality": 0.5, "familiarity": "wizard"}', "intermediate", False),             # invalid stored value
    ('{"quality": 0.5, "familiarity": 7}', "intermediate", False),
])
def test_stored_preferences_load_safely_and_the_level_is_never_a_weight(stored, level, chosen):
    row = {"user_id": "u", "name": "n", "email": "e@x.io", "user_group": "developer", "routing_preferences": stored, "accessibility_preferences": "{}",
           "theme_preference": "system", "preferences_customized": 0}
    p = user_store._row_to_profile(row)
    assert (p.familiarity, p.familiarity_set) == (level, chosen)
    assert set(p.get_routing_weights()) == set(RoutingPreferences.model_fields) and sum(p.get_routing_weights().values()) == pytest.approx(1, abs=0.01)


@pytest.mark.parametrize("path,body", [
    ("/api/v1/auth/register", {"name": "a", "email": "a@example.com", "password": "password123", "user_group": "developer", "familiarity": "expert"}),
    ("/api/v1/auth/register", {"name": "a", "email": "a@example.com", "password": "password123", "user_group": "developer", "familiarity": ""}),
])
def test_registration_rejects_an_invalid_level(path, body):
    assert TestClient(app).post(path, json=body).status_code == 422


def test_preference_update_rejects_an_invalid_level():
    with pytest.raises(ValueError):
        UpdatePreferencesRequest(routing_preferences=RoutingPreferences(), familiarity="expert")


# ── routing guarantee ───────────────────────────────────────────────────────
def snapshot(res):
    return {"scores": {r.model_id: (r.robust_score, r.score_upper, r.utilities, r.contributions) for r in res.candidates},
            "excluded": sorted((e.model_id, e.code) for e in res.exclusions), "decision": res.selection.decision_status,
            "tied_set": sorted([res.selection.selected_model_id or "", *res.selection.alternative_ids]) if res.selection.decision_status == "indistinguishable" else None,
            "weights": res.preferences.weights, "confidence_level": res.selection.confidence_level}


@pytest.mark.parametrize("query", QUERIES)
def test_no_level_changes_scores_filters_weights_or_decision_status(query):
    base = route(query)
    for level in F.LEVELS:
        res = route(query, level)
        a, b = snapshot(base), snapshot(res)
        assert {k: v for k, v in a.items() if k != "confidence_level"} == {k: v for k, v in b.items() if k != "confidence_level"}
        # order may differ only between candidates with exactly equal scores
        assert [r.robust_score for r in res.candidates] == [r.robust_score for r in base.candidates]


@pytest.mark.parametrize("query", QUERIES)
def test_no_choice_and_intermediate_leave_the_order_exactly_as_before(query):
    base, mid = route(query), route(query, "intermediate")
    assert [r.model_id for r in base.candidates] == [r.model_id for r in mid.candidates] and not mid.familiarity["changed_listing_order"]
    assert base.familiarity == {"level": None, "chosen": False, "changed_listing_order": False, "effect": F.effect_statement(None, False)}


@pytest.mark.parametrize("query", QUERIES)
def test_within_equal_scores_the_chosen_access_type_comes_first(query):
    models = {m.model_id: m for m in approved_models()}
    for level in ("beginner", "proficient"):
        rows = route(query, level).candidates
        for a, b in zip(rows, rows[1:]):
            if a.robust_score == b.robust_score and a.preferred_provider == b.preferred_provider and a.estimated_cost_usd == b.estimated_cost_usd:
                assert F.access_rank(models[a.model_id], level) <= F.access_rank(models[b.model_id], level)


def test_a_beginner_tie_is_reordered_and_says_so_without_claiming_a_winner():
    res = route("Which model API should I integrate into my app?", "beginner")
    ranks = [r.familiarity_rank for r in res.candidates]
    assert res.familiarity["level"] == "beginner"
    if res.familiarity["changed_listing_order"]:
        assert "not a quality difference" in res.familiarity["effect"] and res.familiarity["effect"] in res.selection.caveats
    assert set(ranks) <= {0, 1}


def test_familiarity_can_change_which_tied_candidate_is_listed_first():
    """At least one real query must show the effect, otherwise the integration would be inert."""
    changed = [(q, lvl) for q in QUERIES for lvl in ("beginner", "proficient") if route(q, lvl).familiarity["changed_listing_order"]]
    assert changed


def test_the_level_never_rescues_an_excluded_candidate_or_beats_a_higher_score():
    res = route("Generate a photorealistic image of a lighthouse", "beginner", excluded_providers=["Google"])
    assert all(r.provider != "Google" for r in res.candidates) and [r.robust_score for r in res.candidates] == sorted((r.robust_score for r in res.candidates), reverse=True)


def test_provenance_fingerprint_records_the_level():
    q = QUERIES[0]
    assert route(q).provenance["fingerprint"] != route(q, "beginner").provenance["fingerprint"]
    assert route(q, "beginner").provenance["fingerprint"] == route(q, "beginner").provenance["fingerprint"]

"""The learned classifier, the optional semantic layer and the three-voter ensemble that decides a request's category.

Held-out and validation sets live in tests/data/. The held-out set is never used for training or fitting (scripts/routing_training_data.py drops any training prompt that equals
or nearly equals one of its prompts, and a test below checks that). No network, no database."""
import json
import os
os.environ.setdefault("JWT_SECRET", "unit-test-only-secret-do-not-use-in-production")

from pathlib import Path

import pytest

from app.core.config import settings
from app.services.routing_engine import ecosystem, ensemble, learned, semantic, understanding

DATA = Path(__file__).resolve().parent / "data"
HELD = [json.loads(l) for l in (DATA / "heldout_prompts.jsonl").read_text().splitlines() if l.strip()]
VALID = [json.loads(l) for l in (DATA / "validation_prompts.jsonl").read_text().splitlines() if l.strip()]
TRAIN = [json.loads(l) for l in (Path(learned.MODEL_PATH).parent / "routing_examples.jsonl").read_text().splitlines() if l.strip()]


@pytest.fixture(autouse=True)
def approved_pool():
    saved = settings.POOL_SOURCE
    settings.POOL_SOURCE = "approved"
    yield
    settings.POOL_SOURCE = saved


@pytest.fixture
def no_semantic(monkeypatch):
    """What runs in a deployment that does not ship the optional model."""
    monkeypatch.setitem(semantic._state, "tried", True)
    monkeypatch.setitem(semantic._state, "model", None)
    yield


def accuracy(rows):
    return sum(understanding.analyze(r["query"]).category.category == r["category"] for r in rows) / len(rows)


def test_no_training_prompt_equals_a_held_out_prompt():
    held = {r["query"].strip().lower() for r in HELD}
    assert not [r["query"] for r in TRAIN if r["query"].strip().lower() in held]


def test_validation_and_held_out_sets_are_disjoint():
    assert not {r["query"].lower() for r in HELD} & {r["query"].lower() for r in VALID}


def test_the_trained_model_exists_covers_every_category_and_is_deterministic():
    m = learned.load()
    assert m and set(m["categories"]) == set(learned.CATEGORIES) and m["trained_on"] >= 800
    a, b = learned.predict("Make a ten second video of a cat"), learned.predict("Make a ten second video of a cat")
    assert a == b and a["category"] == "video"
    assert abs(sum(a["probabilities"].values()) - 1.0) < 1e-3


def test_the_learned_classifier_alone_beats_chance_by_a_wide_margin_on_unseen_prompts():
    ok = sum(learned.predict(r["query"])["category"] == r["category"] for r in HELD) / len(HELD)
    assert ok >= 0.70, ok                                       # measured 0.73; seven categories, so chance is 0.14


def test_the_full_pipeline_on_unseen_prompts_clearly_beats_the_rules_alone():
    rules_ok = sum((lambda sc: (max(sc, key=sc.get) if max(sc.values()) > 0 else "conversational") == r["category"])(ecosystem.rule_scores(r["query"])[0]) for r in HELD) / len(HELD)
    full = accuracy(HELD)
    assert full >= rules_ok + 0.15, (rules_ok, full)           # measured: rules 0.70, pipeline 0.93 with the semantic model, 0.89 without


@pytest.mark.skipif(not semantic.available(), reason="optional semantic model not installed (scripts/fetch_semantic_model.py)")
def test_with_the_semantic_layer_installed_unseen_accuracy_is_at_least_90_percent():
    assert accuracy(HELD) >= 0.90


def test_without_the_semantic_layer_the_pipeline_still_clearly_beats_the_rules(no_semantic):
    acc = accuracy(HELD)
    assert acc >= 0.85, acc                                    # measured 0.89
    assert ensemble.decide("Show me a clip of rain on a window")["configuration"] == "without_semantic"


def test_a_voter_can_be_outvoted_and_the_rules_are_not_the_only_say():
    p = understanding.analyze("My band needs a track for our demo, can you help?")
    assert p.category.category == "music_voice" and p.category_votes["voters"]["rules"] is None
    assert "learned_ensemble" in " ".join(p.category.signals)


def test_an_explicit_imperative_matched_by_the_rules_is_not_overruled():
    p = understanding.analyze("Analyse this dataset and prepare a presentation.")
    assert p.category.category == "document_design"


def test_a_topic_about_a_medium_is_not_a_request_for_it():
    for q in ("How would a text-to-speech system work internally?", "Explain how image generation models like diffusion work"):
        assert understanding.analyze(q).category.category == "conversational", q


def test_negated_code_and_apps_that_merely_handle_media_are_read_correctly():
    assert understanding.analyze("Don't write any code, just explain what a closure is").category.category == "conversational"
    assert understanding.analyze("Create an app that lets users upload photos and tags them automatically").category.category == "coding"
    assert understanding.analyze("Write a short dialogue between a robot and a gardener").category.category == "conversational"


def test_a_text_artefact_about_a_medium_cannot_be_routed_to_that_medium():
    p = understanding.analyze("Create a 30-second narrated script and a shot list for an explainer video about password safety.")
    assert p.category.category == "conversational"


def test_too_short_a_request_is_asked_about_not_guessed():
    for q in ("Music.", "fix this", "Fix this."):
        p = understanding.analyze(q)
        assert p.needs_clarification, q
        assert p.classification_confidence <= 0.45, (q, p.classification_confidence)


def test_an_explicit_task_type_bypasses_the_voters():
    p = understanding.analyze("Show me a clip of rain on a window", "coding")
    assert p.category_votes is None and p.category.category == "coding" and p.user_hint_applied == "coding"


def test_stated_confidence_is_higher_when_right_than_when_wrong_on_unseen_prompts():
    right, wrong = [], []
    for r in HELD:
        p = understanding.analyze(r["query"])
        (right if p.category.category == r["category"] else wrong).append(p.classification_confidence)
    assert wrong and sum(right) / len(right) > sum(wrong) / len(wrong) + 0.10


def test_the_semantic_layer_is_deterministic_and_optional():
    if not semantic.available():
        assert semantic.predict("hello there") is None
        return
    assert semantic.predict("a lullaby for my baby") == semantic.predict("a lullaby for my baby")

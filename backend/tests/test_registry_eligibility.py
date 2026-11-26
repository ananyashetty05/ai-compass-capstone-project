"""Audit regressions: what makes a registry candidate eligible. Hermetic."""
import pytest

from app.services.routing_engine import filtering, preferences, registry_discovery as RD, requirements, understanding
from app.services.model_intel import capability_registry as CR
from tests.test_registry_pipeline import cap, lang, need, view


def candidates(query, capability_names, *, languages=(), pivot=None):
    """One developer-route model holding exactly the given verified capabilities, passed through discovery and the real hard-constraint filter."""
    profile = understanding.analyze(query)
    req = requirements.derive(query, profile)
    profile.capability_requirement = req
    modal = {"image_understanding": ("image", "text"), "video-understanding": ("video", "text"), "speech-to-text": ("audio", "text"), "text-to-speech": ("text", "audio")}
    rows = [{**cap("d:m", c, "provider_documented", inp=(modal.get(c, ("text", "text"))[0],), out=(modal.get(c, ("text", "text"))[1],)), "pivot_language": pivot} for c in capability_names]
    caps = CR.resolve(rows, [lang("d:m", c, t, d) for c, t, d in languages])
    match = RD.match_requirement(caps["d:m"], req)
    if not match["eligible"]:
        return [], match["unmet"]
    m = view("d:m", "Dev Model", "dev-1")
    m.use_categories, m.primary_category, m.model_type, m.provider_role = ["developer"], "developer", "chat", "model_developer"
    cand = RD._candidate(m, caps["d:m"], match["matched"], req, [])
    ok, excluded = filtering.filter_candidates([cand], profile, preferences.resolve(profile, saved_weights=None))
    return ok, [e.code for e in excluded]


@pytest.mark.parametrize("query,caps", [
    ("Fix this bug in my Python function", ["text-generation", "coding"]),
    ("Prove rigorously, step by step, that sqrt(2) is irrational", ["text-generation", "reasoning"]),
    ("Describe what is in this image", ["image_understanding", "text-generation"]),
    ("Summarize what happens in this video", ["video-understanding", "text-generation"]),
])
def test_a_specialised_capability_does_not_imply_general_chat_suitability(query, caps):
    ok, why = candidates(query, caps)
    assert not ok and why == ["developer_only_model"]
    ok, _ = candidates(query, caps + ["general-assistant"])
    assert len(ok) == 1 and ok[0].registry["gate_basis"] == "documented general-purpose assistant"


def test_general_assistant_evidence_does_not_replace_the_task_capability():
    ok, unmet = candidates("Fix this bug in my Python function", ["text-generation", "general-assistant"])
    assert not ok and any(u.startswith("coding") for u in unmet)


@pytest.mark.parametrize("query,capability,languages", [
    ("Convert this Hindi text to speech", "text-to-speech", [("text-to-speech", "hi", "output")]),
    ("Transcribe this Marathi recording", "speech-to-text", [("speech-to-text", "mr", "input")]),
])
def test_dedicated_task_models_remain_eligible(query, capability, languages):
    ok, _ = candidates(query, [capability], languages=languages)
    assert len(ok) == 1 and ok[0].registry["gate_basis"] == f"dedicated task: {capability}"


@pytest.mark.parametrize("pair,eligible", [(("Hindi", "Tamil"), False), (("Hindi", "English"), True), (("English", "Tamil"), True)])
def test_pivot_only_translation_models_do_not_claim_other_pairs(pair, eligible):
    langs = [("translation", t, d) for t in ("hi", "ta", "en") for d in ("input", "output")]
    ok, why = candidates(f"Translate this text from {pair[0]} to {pair[1]}", ["translation"], languages=langs, pivot="en")
    assert bool(ok) is eligible and (eligible or any("only to or from 'en'" in u for u in why))


def test_unknown_modality_is_not_compliant():
    caps = CR.resolve([cap("a", "speech-to-text", "provider_documented", inp=(), out=())])
    assert not RD.match_requirement(caps["a"], need("Transcribe this audio"))["eligible"]


def test_tool_calling_stays_mandatory_when_the_request_asks_the_model_to_use_it():
    assert "tool_calling" in need("Use function calling to tell me the weather").capabilities
    assert "tool_calling" not in need("Write a Python script that parses a function calling response and fix the bug").capabilities

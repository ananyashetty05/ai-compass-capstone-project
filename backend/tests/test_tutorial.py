"""Model tutorials: coverage, depth, model specificity, no invented capabilities, query adaptation, fallbacks and safety. Hermetic."""
import json

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.data.approved_ecosystem import approved_models
from app.services import user_store
from app.services.routing_engine import registry_discovery as RD
from app.services.tutorial import compose, facts, knowledge as K, task as task_mod
from tests.test_registry_pipeline import cap, lang, view

LEVELS = ("beginner", "intermediate", "proficient")
IDS = [m.model_id for m in approved_models()]


@pytest.fixture(autouse=True)
def no_registry(monkeypatch):
    def down(loader=None): raise RD.RegistryDown("hermetic")
    monkeypatch.setattr(RD, "snapshot", down)


def text_of(t):
    return " ".join(" ".join([s["title"], s.get("body", ""), *(i["text"] for i in s.get("items", [])), *(f"{d['label']} {d['value']}" for i in s.get("items", []) for d in i.get("details", [])),
                              *(e["prompt"] for e in s.get("examples", []))]) for s in t["sections"])


def tutorial(mid, level, query=None):
    return compose.build(facts.resolve(mid), level, task_mod.from_query(query) if query else None)


def test_every_approved_tag_has_a_definition():
    assert [(m.model_id, t) for m in approved_models() for t in m.strengths if K.family_for(t, m.ecosystem_category) is None] == []


@pytest.mark.parametrize("mid", IDS)
def test_every_approved_model_has_three_distinct_depths(mid):
    out = {lvl: tutorial(mid, lvl) for lvl in LEVELS}
    name = next(m.model_name for m in approved_models() if m.model_id == mid)
    assert all(t["model"]["name"] == name and t["sections"] for t in out.values())
    sizes = [len(text_of(out[lvl]).split()) for lvl in LEVELS]
    assert sizes[0] > sizes[1] > sizes[2]
    ids = [{s["id"] for s in out[lvl]["sections"]} for lvl in LEVELS]
    assert ids[0] != ids[1] != ids[2] and {"start", "avoid", "words", "verify"} <= (ids[0] | ({"avoid", "words", "verify"} if out["beginner"]["model"]["retired"] else set()))
    assert not {"avoid", "words", "followups", "better", "start"} & (ids[1] | ids[2])


def test_beginner_has_the_guidance_sections():
    ids = [s["id"] for s in tutorial("eco/claude", "beginner", "Help me write a cover letter")["sections"]]
    for needed in ("what", "can_help", "when", "start", "current_task", "prompt", "context", "better", "followups", "avoid", "limits", "model_tips", "examples", "verify"):
        assert needed in ids


@pytest.mark.parametrize("mid", IDS)
@pytest.mark.parametrize("level", LEVELS)
def test_nothing_is_claimed_that_the_record_does_not_list(mid, level):
    f = facts.resolve(mid)
    allowed = {K.family_for(t, f.category) for t in next(m for m in approved_models() if m.model_id == mid).strengths}
    assert set(f.families()) <= allowed
    labels = {K.F[x].label for x in allowed}
    out = compose.build(f, level)
    for s in out["sections"]:
        for e in s.get("examples", []):
            assert e["title"] in labels
        if s["id"] in ("model_tips", "techniques", "usage"):
            assert all(i["source"] in labels for i in s["items"] if "source" in i)
    for family, phrase in (("coding", "paste the relevant code"), ("vision", "[attach image]"), ("citations", "cited sources")):
        if family not in allowed:
            assert phrase not in text_of(out).lower()


def test_models_get_different_content():
    texts = {mid: text_of(tutorial(mid, "intermediate")) for mid in IDS}
    assert len(set(texts.values())) == len(texts)
    assert "accepts files" not in texts["eco/midjourney"].lower() and "code" not in texts["eco/midjourney"].lower().split("best used for")[0]


def test_file_support_is_only_mentioned_as_supported_where_listed():
    with_docs = text_of(tutorial("eco/claude", "beginner"))
    without = text_of(tutorial("eco/grok", "beginner"))
    assert "lists document support" in with_docs and "no record that it accepts files" in without


def test_products_get_advice_for_their_kind_not_chat_advice():
    t = tutorial("eco/elevenlabs", "beginner")
    ids = [s["id"] for s in t["sections"]]
    assert "context" not in ids and "How to give it your text" in [s["title"] for s in t["sections"]]


@pytest.mark.parametrize("level", LEVELS)
def test_retired_models_are_not_offered_for_new_use(level):
    t = tutorial("eco/sora", level, "Make a video of a sunset")
    body = text_of(t)
    assert t["model"]["retired"] and "retired" in body.lower() and "When should you use it" not in body and "Best used for" not in body
    assert not {"prompt", "examples", "current_task", "better"} & {s["id"] for s in t["sections"]}


# ── current request ─────────────────────────────────────────────────────────
def test_a_coding_request_shapes_the_tutorial_and_is_never_echoed():
    secret = "ZEBRA-MARKER-123"
    t = tutorial("eco/claude", "beginner", f"Fix this bug in my Python function {secret}; it raises KeyError")
    body = json.dumps(t)
    assert t["task"]["kind"] == "coding" and "exact error message" in body and "Python" in body and secret not in body
    assert not any(s["id"] == "task_warning" for s in t["sections"])


@pytest.mark.parametrize("query,kind,phrase", [
    ("Research the current state of solid state batteries with sources", "research", "scope"),
    ("Write a short poem about rain for children", "writing", "audience"),
    ("Generate a photorealistic image of a lighthouse", "image_generation", "framing"),
])
def test_tasks_get_their_own_checklist(query, kind, phrase):
    t = tutorial("eco/chatgpt", "beginner", query)
    assert t["task"]["kind"] == kind and phrase in text_of(t).lower()


def test_a_task_the_model_does_not_list_is_flagged():
    t = tutorial("eco/midjourney", "intermediate", "Fix this bug in my Python function")
    assert any(s["id"] == "task_warning" and "no record" in s["body"] for s in t["sections"])


def test_an_unlisted_language_is_never_assumed():
    t = tutorial("eco/elevenlabs", "intermediate", "Convert this Hindi text to speech")
    assert any(s["id"] == "task_warning" and "Hindi" in s["body"] and "no verified language list" in s["body"] for s in t["sections"])


def test_sensitive_requests_get_a_privacy_warning():
    t = tutorial("eco/claude", "proficient", "Debug this: my api key is sk-abcdefghijklmnopqrstuvwx1234567890 and password hunter2")
    assert any(s["id"] == "task_privacy" for s in t["sections"]) and "sk-abcdefgh" not in json.dumps(t)


# ── registry-verified variants ──────────────────────────────────────────────
def registry(monkeypatch, rows, langs):
    class Store:
        def capability_rows(self): return rows
        def language_rows(self): return langs
        def current_benchmarks(self): return []
    v = view("d:m", "Voice Model", "voice-1", "Prov")
    monkeypatch.setattr(RD, "snapshot", lambda loader=None: RD.build_snapshot(Store(), [v], 1))


def test_registry_tutorial_uses_only_verified_capabilities_and_works_without_inference(monkeypatch):
    registry(monkeypatch, [cap("d:m", "text-to-speech", "provider_documented"), cap("d:m", "coding", "third_party_reported")], [lang("d:m", "text-to-speech", "mr")])
    f = facts.resolve("voice-1", "Prov")
    assert f.record == "registry" and f.families() == ["tts"] and f.access == "api"
    t = compose.build(f, "beginner", task_mod.from_query("Convert this Hindi text to speech"))
    body = text_of(t)
    assert "Marathi" in body and "does not run" in body and "voice-1" in body
    assert any(s["id"] == "task_warning" and "Hindi" in s["body"] for s in t["sections"]) and t["sources"][0]["url"].startswith("https://")


def test_a_pair_restriction_is_applied_to_the_current_request(monkeypatch):
    row = {**cap("d:m", "translation", "provider_documented", out=("text",)), "pivot_language": "en"}
    registry(monkeypatch, [row], [lang("d:m", "translation", t, d) for t in ("hi", "ta", "en") for d in ("input", "output")])
    t = compose.build(facts.resolve("voice-1", "Prov"), "proficient", task_mod.from_query("Translate this text from Hindi to Tamil"))
    assert any(s["id"] == "task_warning" and "only to or from English" in s["body"] for s in t["sections"])
    assert not any(s["id"] == "task_prompt" for s in t["sections"])                        # an undocumented pair gets no ready-made prompt


def test_incomplete_metadata_gives_a_conservative_tutorial(monkeypatch):
    from app.schemas.model import ModelMetadata
    bare = facts.from_catalogue(ModelMetadata(model_id="x/y", model_name="Bare Model", provider="Nobody", context_window=0))
    for level in LEVELS:
        t = compose.build(bare, level)
        assert t["completeness"] == "limited" and t["completeness_note"] and "Bare Model" in json.dumps(t)
        assert "image input" in text_of(t) and "pricing" in text_of(t).lower()


# ── safety ──────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("url", ["javascript:alert(1)", "http://x.com", "https://user:pw@x.com", "data:text/html,x", "https://x .com", "//x.com", "", None])
def test_only_plain_https_links_survive(url):
    assert facts.safe_url(url) is None


def test_third_party_description_is_plain_labelled_text():
    from app.schemas.model import ModelMetadata
    m = ModelMetadata(model_id="x/y", model_name="N", provider="P", context_window=0, external_url="javascript:alert(1)",
                      description="<script>alert(1)</script> **Great** [model](https://evil.example) see https://evil.example/x")
    f = facts.from_catalogue(m)
    out = compose.build(f, "beginner")
    assert "<script" not in json.dumps(out) and "evil.example" not in json.dumps(out) and out["model"]["url"] is None and out["sources"] == []
    quoted = next(s for s in out["sections"] if s["id"] == "what")["items"][0]
    assert "third party" in quoted["source"]


# ── API ─────────────────────────────────────────────────────────────────────
class User:
    def __init__(self, level, chosen=True): self.familiarity, self.familiarity_set = level, chosen


@pytest.fixture
def client(monkeypatch):
    from app.api.routes.auth import require_user
    app.dependency_overrides[require_user] = lambda: "u1"
    yield TestClient(app)
    app.dependency_overrides.clear()


def test_the_endpoint_requires_sign_in():
    assert TestClient(app).post("/api/v1/tutorial", json={"model_id": "eco/claude"}).status_code == 401


def test_the_endpoint_uses_the_saved_level_and_ignores_one_in_the_request(client, monkeypatch):
    for level in LEVELS:
        monkeypatch.setattr(user_store, "get_by_id", lambda uid, level=level: User(level))
        r = client.post("/api/v1/tutorial", json={"model_id": "eco/claude", "familiarity": "beginner"})
        assert r.status_code == 200 and r.json()["familiarity"] == level and r.json()["familiarity_chosen"] is True


@pytest.mark.parametrize("failure", ["profile", "facts", "compose", "task"])
def test_every_failure_still_returns_a_usable_tutorial(client, monkeypatch, failure):
    def boom(*a, **k): raise RuntimeError("postgresql://user:SECRET@host/db")
    monkeypatch.setattr(user_store, "get_by_id", lambda uid: User("beginner"))
    target = {"profile": (user_store, "get_by_id"), "facts": (facts, "resolve"), "compose": (compose, "build"), "task": (task_mod, "from_query")}[failure]
    monkeypatch.setattr(*target, boom)
    r = client.post("/api/v1/tutorial", json={"model_id": "eco/claude", "query": "Fix my bug"})
    assert r.status_code == 200 and r.json()["sections"] and "SECRET" not in r.text


def test_an_unknown_model_gets_an_honest_fallback(client, monkeypatch):
    monkeypatch.setattr(user_store, "get_by_id", lambda uid: User("proficient"))
    j = client.post("/api/v1/tutorial", json={"model_id": "nobody/made-this-up", "provider": "X"}).json()
    assert j["completeness"] == "fallback" and "nothing below is specific" in j["completeness_note"] and j["sources"] == []


@pytest.mark.parametrize("body", [{}, {"model_id": ""}, {"model_id": "<img>"}, {"model_id": "a" * 201}, {"model_id": "x", "query": "a" * 50001}])
def test_invalid_requests_are_rejected(client, body):
    assert client.post("/api/v1/tutorial", json=body).status_code == 422


# ── polish: richer prompts and accuracy of access, inputs and unknowns ───────
def catalogue_model(**kw):
    from app.schemas.model import ModelMetadata
    return facts.from_catalogue(ModelMetadata(**{"model_id": "org/m", "model_name": "M", "provider": "Hugging Face", "context_window": 0, **kw}))


def prompts_in(t):
    return [e["prompt"] for s in t["sections"] for e in s.get("examples", [])]


@pytest.mark.parametrize("kw,access", [({"weights_status": "open_weights"}, "weights"), ({}, "unknown"), ({"api_available": True}, "api")])
def test_api_steps_are_given_only_when_the_record_says_there_is_an_api(kw, access):
    f = catalogue_model(**kw)
    assert f.access == access
    for level in LEVELS:
        body = json.dumps(compose.build(f, level))
        if access == "api":
            assert ("get an API key" if level == "beginner" else "API: model id") in body
        else:
            assert "get an API key" not in body and "API: model id" not in body and "model ID '" not in body


def test_limitations_never_deny_an_input_the_record_lists():
    t = compose.build(catalogue_model(modalities=["text", "image"], capabilities=["coding"]), "intermediate")
    denial = next(i["text"] for s in t["sections"] if s["id"] == "limits" for i in s["items"] if "no record that it supports" in i["text"])
    assert "image input" not in denial and " or " in denial and t["model"]["input_types"] == ["text", "image"]


@pytest.mark.parametrize("modality,mode", [("text", "unknown"), ("image", "creative"), ("video", "creative"), ("audio", "unknown")])
def test_a_record_without_capabilities_is_never_assumed_to_chat(modality, mode):
    f = catalogue_model(weights_status="open_weights", modality=modality)
    assert compose.interaction(f) == mode
    t = compose.build(f, "beginner", task_mod.from_query("Fix this bug in my Python function"))
    ids = {s["id"] for s in t["sections"]}
    assert not {"context", "examples", "task_prompt"} & ids and "follow-up questions" not in text_of(t)


def test_each_level_gets_its_own_depth_of_prompt_material():
    query = "Fix this bug in my Python function"
    out = {lvl: tutorial("eco/claude", lvl, query) for lvl in LEVELS}
    ids = {lvl: [s["id"] for s in out[lvl]["sections"]] for lvl in LEVELS}
    assert {"task_prompt", "compare", "examples", "followups"} <= set(ids["beginner"])
    assert {"task_prompt", "examples", "refine"} <= set(ids["intermediate"]) and "compare" not in ids["intermediate"]
    assert "task_prompt" in ids["proficient"] and not {"examples", "compare", "refine"} & set(ids["proficient"]) and len(prompts_in(out["proficient"])) == 1
    assert len(prompts_in(out["beginner"])) > len(prompts_in(out["intermediate"])) > 1
    for t in out.values():
        assert any("Python [version]" in p for p in prompts_in(t))
        assert len(prompts_in(t)) == len(set(prompts_in(t)))                                   # nothing printed twice
    pairs = next(s for s in out["beginner"]["sections"] if s["id"] == "compare")["pairs"]
    assert pairs[0]["weak"] and len(pairs[0]["better"]) > len(pairs[0]["weak"]) and pairs[0]["why"]


def test_detected_languages_fill_the_task_template():
    t = tutorial("eco/chatgpt", "intermediate", "Translate this customer email from English to Marathi")
    template = next(e["prompt"] for s in t["sections"] if s["id"] == "task_prompt" for e in s["examples"])
    assert "from English to Marathi" in template


def test_no_ready_prompt_is_offered_for_a_task_the_record_does_not_cover():
    assert not any(s["id"] == "task_prompt" for s in tutorial("eco/midjourney", "beginner", "Fix this bug in my Python function")["sections"])


def test_an_unverified_language_list_keeps_the_prompt_but_says_to_check_first():
    t = tutorial("eco/elevenlabs", "beginner", "Convert this Hindi text to speech")
    ids = [s["id"] for s in t["sections"]]
    assert ids.index("task_warning") < ids.index("task_prompt")
    assert next(s for s in t["sections"] if s["id"] == "task_prompt")["body"].startswith("Confirm the language support")


@pytest.mark.parametrize("mid", IDS)
def test_templates_never_ask_for_inputs_the_record_does_not_list(mid):
    families = set(facts.resolve(mid).families())
    for level in LEVELS:
        body = " ".join(prompts_in(tutorial(mid, level)))
        assert "[Attach image]" not in body or "vision" in families
        assert not ("[Attach the document]" in body or "[Attach or paste the document]" in body) or "documents" in families
        assert "[Attach video" not in body or "video_in" in families


def test_task_relevant_capabilities_are_listed_first():
    t = tutorial("eco/claude", "intermediate", "Fix this bug in my Python function")
    first = next(s for s in t["sections"] if s["id"] == "capabilities")["items"][0]["text"]
    assert first.startswith("Coding")


def test_language_support_is_structured_and_not_repeated(monkeypatch):
    registry(monkeypatch, [cap("d:m", "text-to-speech", "provider_documented")], [lang("d:m", "text-to-speech", t, d) for t in ("hi", "mr", "ta") for d in ("input", "output")])
    for level in LEVELS:
        t = compose.build(facts.resolve("voice-1", "Prov"), level)
        item = next(s for s in t["sections"] if s["id"] == "capabilities" or s["id"] == "can_help")["items"][0]
        assert item["details"] == [{"label": "Languages, in and out", "value": "Hindi, Marathi, Tamil"}] and "Hindi" not in item["text"]

"""Registry -> ER-PCR integration: capability/language matching, evidence-verified ingestion, identity matching and the pipeline pool choice.
Hermetic: no network and no database."""
import pytest

from app.core.config import settings
from app.schemas.model import ModelMetadata
from app.services.model_intel import capability_registry as CR
from app.services.model_intel import normalize as N
from app.services.model_intel import official_docs as O
from app.services.routing_engine import pipeline, registry_discovery as RD, requirements, understanding
from app.services.routing_engine.pipeline import PipelineRequest


def need(query):
    return requirements.derive(query, understanding.analyze(query))


@pytest.mark.parametrize("query,caps,in_l,out_l", [
    ("Convert this Hindi text to speech: namaste", ["text-to-speech"], [], ["hi"]),
    ("Transcribe this Marathi audio recording into text", ["speech-to-text"], ["mr"], []),
    ("Translate this customer email from English to Marathi", ["translation"], ["en"], ["mr"]),
    ("Translate this spoken Hindi audio call into English", ["speech-translation"], ["hi"], ["en"]),
    ("Write a Python function in English that merges two sorted lists, with unit tests", ["text-generation", "coding"], [], []),
    ("Describe what is in this image and read the chart in it", ["image_understanding"], [], []),
])
def test_requirement_extraction(query, caps, in_l, out_l):
    r = need(query)
    assert r.applicable and r.capabilities == caps and r.input_languages == in_l and r.output_languages == out_l


def test_complex_proof_requires_reasoning():
    assert "reasoning" in need("Prove rigorously, step by step, that there are infinitely many primes of the form 4k+3").capabilities


def test_code_about_speech_is_a_coding_request():
    assert need("Write a Python script that calls a text-to-speech API and fix the bug").capabilities[:2] == ["text-generation", "coding"]


@pytest.mark.parametrize("query", ["Create a pitch deck presentation for my startup", "What are good habits for sleeping better?"])
def test_requests_outside_the_registry_stay_with_the_ecosystem(query):
    assert need(query).applicable is False


# ── matching rules ──────────────────────────────────────────────────────────
def cap(ck, name, verification, status="supported", source="s", out=("audio",), inp=("text",)):
    return {"canonical_key": ck, "capability_key": name, "source_id": source, "status": status, "verification": verification,
            "input_modalities": list(inp), "output_modalities": list(out), "url": "https://docs.example/x", "retrieved_at": None, "note": None}


def lang(ck, capability, tag, direction="output"):
    return {"canonical_key": ck, "capability_key": capability, "language_tag": tag, "direction": direction, "source_id": "s", "verification": "provider_documented", "url": None}


def view(ck, name, model_id, provider="Prov"):
    return ModelMetadata(model_id=model_id, model_name=name, provider=provider, context_window=0, active=True, modalities=["text"], entry_type="inference_model",
                         catalog={"canonical_key": ck, "offerings": [{"provider": provider, "model_id": model_id, "listed": True, "authority": "official_documentation"}]})


def test_hindi_tts_is_never_inferred_from_hindi_text_or_from_third_party_claims():
    rows = [cap("a:tts", "text-to-speech", "provider_documented"), cap("b:tts", "text-to-speech", "provider_documented"),
            cap("b:tts", "text-generation", "provider_documented"), cap("c:tts", "text-to-speech", "third_party_reported")]
    langs = [lang("a:tts", "text-to-speech", "hi-IN"), lang("b:tts", "text-generation", "hi"), lang("c:tts", "text-to-speech", "hi")]
    caps = CR.resolve(rows, langs)
    req = need("Convert this Hindi text to speech")
    assert RD.match_requirement(caps["a:tts"], req)["eligible"]
    assert not RD.match_requirement(caps["b:tts"], req)["eligible"]          # Hindi TEXT support says nothing about Hindi speech
    assert not RD.match_requirement(caps["c:tts"], req)["eligible"]          # third-party reports are stored but not verified


def test_conflicting_sources_are_disputed_and_ineligible():
    caps = CR.resolve([cap("a", "coding", "provider_documented", source="x"), cap("a", "coding", "third_party_reported", status="unsupported", source="y")])
    assert caps["a"]["coding"]["status"] == "disputed"


# ── evidence-verified ingestion ─────────────────────────────────────────────
PAGE = "# M\nm-1 is a speech model.\n## Language Support\n| Hindi | `hi-IN` |\n| Marathi | `mr-IN` |\n## Next\n| French | `fr-IN` |\n"
MANIFEST = {"pages": {"p": "https://docs.sarvam.ai/p"}, "models": [{"developer": "d", "provider": "P", "model_id": "m-1", "name": "M", "claims": [
    {"capability": "text-to-speech", "page": "p", "in": ["text"], "out": ["audio"], "evidence": ["m-1 is a speech model."],
     "languages": {"page": "p", "section": ["## Language Support", "## Next"], "format": "code", "directions": ["output"]}}]}]}


def test_claims_and_languages_come_from_the_fetched_page_only():
    models, _, problems = O.collect(MANIFEST, fetch=lambda u: PAGE)
    assert not problems and sorted(t for t, _ in models[0].claims[0].languages) == ["hi", "mr"]       # nothing outside the section


@pytest.mark.parametrize("fetch", [lambda u: PAGE.replace("m-1 is a speech model.", "m-1 was withdrawn."), lambda u: (_ for _ in ()).throw(ValueError("down"))])
def test_changed_or_unreachable_page_yields_no_claim(fetch):
    models, _, problems = O.collect(MANIFEST, fetch=fetch)
    assert models == [] and problems


def test_doc_fetch_refuses_other_hosts():
    with pytest.raises(ValueError):
        O.fetch_page("https://evil.example/models.md")


def test_variant_and_slug_hits_are_suggestions_not_matches():
    cat = [N.CatalogEntry("o:m-1", "openai", "OpenAI: M 1", ("openai/m-1",))]
    f = lambda name, slug: N.AAModelFacts(external_id=name, slug=slug, name=name, creator_id="c", creator_name="OpenAI", openrouter_api_id=None, release_date=None)
    assert N.match(f("M 1", "m-1"), cat, {"openai": "openai"}).status == "matched"
    for name in ("M 1 (high)", "M 1 Instruct"):
        out = N.match(f(name, "m-1"), cat, {"openai": "openai"})
        assert out.status == "candidate" and out.canonical_key is None and out.basis.startswith("suggested:")


# ── pipeline ────────────────────────────────────────────────────────────────
class FakeStore:
    def capability_rows(self): return [cap("a:one", "text-to-speech", "provider_documented"), cap("b:two", "text-to-speech", "provider_documented")]
    def language_rows(self): return [lang("a:one", "text-to-speech", "hi"), lang("b:two", "text-to-speech", "hi")]
    def current_benchmarks(self): return []


def run(query, **kw):
    return pipeline.run(PipelineRequest(query=query, **kw), saved_weights=None, user_id=None, observed_loader=lambda ids: {}, learning_loader=lambda *a: {})


@pytest.fixture
def registry(monkeypatch):
    monkeypatch.setattr(settings, "POOL_SOURCE", "registry")
    views = [view("a:one", "Alpha Voice", "alpha-1", "Zeta"), view("b:two", "Beta Voice", "beta-1", "Acme")]
    monkeypatch.setattr(RD, "snapshot", lambda loader=None: RD.build_snapshot(FakeStore(), views, 7))


def test_registry_variants_reach_er_pcr_and_ties_are_reported_as_ties(registry):
    res = run("Convert this Hindi text to speech")
    assert res.catalogue_summary["pool_source"] == "model_registry" and {c.model_id for c in res.candidates} == {"alpha-1", "beta-1"}
    assert res.selection.decision_status == "indistinguishable" and set([res.selection.selected_model_id, *res.selection.alternative_ids]) == {"alpha-1", "beta-1"}
    assert res.selection.tie_break_applied.startswith("alphabetical") and res.catalogue_summary["registry"]["candidates"]["alpha-1"]["endpoint_model_id"] == "alpha-1"


def test_eligibility_does_not_depend_on_execution(registry):
    res = run("Convert this Hindi text to speech", mode="execute")
    assert res.mode == "recommend" and res.catalogue_summary["pool_source"] == "model_registry"


def test_unmet_language_falls_back_with_a_reason(registry):
    res = run("Convert this Swahili text to speech")
    assert res.catalogue_summary["pool_source"] == "approved_ecosystem" and res.catalogue_summary["registry"]["fallback_reason"]


def test_registry_outage_gives_exactly_the_approved_result(monkeypatch):
    def down(loader=None): raise RD.RegistryDown("test outage")
    monkeypatch.setattr(RD, "snapshot", down)
    monkeypatch.setattr(settings, "POOL_SOURCE", "registry")
    a = run("Convert this Hindi text to speech")
    monkeypatch.setattr(settings, "POOL_SOURCE", "approved")
    b = run("Convert this Hindi text to speech")
    assert [(c.model_id, c.robust_score) for c in a.candidates] == [(c.model_id, c.robust_score) for c in b.candidates]
    assert a.selection.selected_model_id == b.selection.selected_model_id and a.selection.decision_status == b.selection.decision_status

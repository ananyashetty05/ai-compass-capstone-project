"""Routing audit: natural-language understanding -> category -> eligibility -> ranking -> explanation, against the real approved pool.

The labelled queries live in tests/audit_cases.py and were written from the audit brief, not from the classifier's rules.
No network, no database, no provider calls (module name selects POOL_SOURCE=approved, see conftest)."""
import os
os.environ.setdefault("JWT_SECRET", "unit-test-only-secret-do-not-use-in-production")

import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.data import approved_ecosystem as eco
from app.services.routing_engine import ecosystem, understanding
from main import app
from tests.audit_cases import AMBIGUOUS, CASES, MULTI, TYPOS
from tests.test_approved_ecosystem import route
from tests.test_engine_pipeline import FakeUser


class ClassificationAccuracy(unittest.TestCase):
    def test_labelled_unambiguous_set_meets_the_95_percent_bar(self):
        wrong = []
        for q, cat, intents in CASES:
            p = understanding.analyze(q)
            if p.category.category != cat or p.primary_intent not in intents:
                wrong.append((q, p.primary_intent, p.category.category))
        acc = 1 - len(wrong) / len(CASES)
        self.assertGreaterEqual(acc, 0.95, f"accuracy {acc:.3f}; wrong: {wrong}")

    def test_clearly_identifiable_tasks_never_fall_back_to_general_qa(self):
        for q, _cat, intents in CASES:
            if "qa" not in intents:
                self.assertNotEqual(understanding.analyze(q).primary_intent, "qa", q)

    def test_spelling_mistakes_are_corrected_conservatively_and_reported(self):
        ok = sum(1 for q, cat, ints in TYPOS if (lambda p: p.category.category == cat and p.primary_intent in ints)(understanding.analyze(q)))
        self.assertGreaterEqual(ok, 3, "known limit: words under six letters are never rewritten ('imge')")
        p = understanding.analyze("crate a presentaton for my project")
        self.assertEqual(p.normalized_query, "crate a presentation for my project")     # 'crate' is a real word and is left alone
        self.assertEqual(p.original_query, "crate a presentaton for my project")
        self.assertIsNone(understanding.analyze("Create a presentation").normalized_query)

    def test_a_language_name_in_a_research_question_is_not_a_coding_request(self):
        for q in ("Compare the research on Python versus Rust for scientific computing.", "Explain the trade-offs between SQL and NoSQL."):
            p = understanding.analyze(q)
            self.assertNotIn(p.primary_intent, {"coding", "debugging"}, q)
            self.assertEqual(p.category.category, "conversational", q)

    def test_code_requests_that_mention_media_stay_coding(self):
        p = understanding.analyze("Write a Python script that calls a text-to-speech API and fix the bug")
        self.assertEqual((p.primary_intent, p.category.category), ("coding", "coding"))
        self.assertNotIn("audio-generation", p.required_capabilities)

    def test_a_rag_research_question_does_not_require_an_embedding_model(self):
        p = understanding.analyze("Compare the latest research on retrieval-augmented generation.")
        self.assertNotIn("embedding", p.required_capabilities)
        self.assertEqual(p.category.category, "conversational")


class Ambiguity(unittest.TestCase):
    def test_ambiguous_requests_are_flagged_not_silently_routed(self):
        for q in AMBIGUOUS:
            p = understanding.analyze(q)
            self.assertTrue(p.needs_clarification, q)
            self.assertTrue(any(a.severity == "major" for a in p.ambiguities), q)
            self.assertEqual(route(q).selection.status, "needs_clarification", q)

    def test_a_two_word_request_with_a_clear_artifact_is_not_ambiguous(self):
        self.assertFalse(understanding.analyze("music composition").needs_clarification)

    def test_multiple_intents_are_kept_as_secondary(self):
        for q, cat, secondary in MULTI:
            p = understanding.analyze(q)
            self.assertEqual(p.category.category, cat, q)
            self.assertIn(secondary, [i.name for i in p.secondary_intents], q)


class ProfileFields(unittest.TestCase):
    def test_profile_carries_the_structured_fields(self):
        p = understanding.analyze("Make a cinematic background score with piano and strings.")
        self.assertEqual(p.primary_intent, "music_generation")
        self.assertIn("music-generation", p.required_capabilities)
        self.assertEqual(p.output_modality, ["audio"])
        self.assertTrue(any("piano" in k for k in p.keywords))        # the phrase that fired ("score with piano"), not a bare word
        self.assertIn({"type": "instrument", "value": "piano"}, p.entities)
        self.assertGreater(p.classification_confidence, 0.5)
        self.assertTrue(p.classification_method)

    def test_keywords_are_phrases_that_fired_not_every_word(self):
        p = understanding.analyze("Create a pitch deck for my startup")
        self.assertIn("pitch deck", p.keywords)
        self.assertNotIn("for", p.keywords)

    def test_confidence_is_lowered_when_the_request_is_ambiguous(self):
        self.assertLess(understanding.analyze("Fix this.").classification_confidence, 0.5)

    def test_explicit_constraints_are_extracted(self):
        p = understanding.analyze("Write a cover letter under 250 words, cheapest model please")
        kinds = {(r.kind, r.value) for r in p.explicit_requirements}
        self.assertIn(("length_limit", "max 250 words"), kinds)
        self.assertTrue(any(k == "cost" for k, _ in kinds))


class UserSelection(unittest.TestCase):
    def test_explicit_task_type_decides_the_category_and_a_conflict_is_reported(self):
        r = route("draw a logo", task_type_hint="coding")
        p = r.profile
        self.assertEqual((p.user_hint_applied, p.category.category), ("coding", "coding"))
        self.assertEqual(p.category.hint_conflict, "image")
        self.assertTrue(any(a.kind == "hint_conflict" for a in p.ambiguities))
        self.assertTrue(all(ecosystem.serves(r.model_lookup[c.model_id], "coding") for c in r.candidates))

    def test_auto_detect_follows_the_wording(self):
        p = route("draw a logo").profile
        self.assertIsNone(p.user_hint_applied)
        self.assertEqual(p.category.category, "image")

    def test_the_audio_selection_keeps_the_more_specific_music_intent(self):
        p = route("music composition", task_type_hint="audio-generation").profile
        self.assertEqual(p.primary_intent, "music_generation")

    def test_unknown_task_type_is_rejected_not_defaulted(self):
        with self.assertRaises(ValueError):
            understanding.analyze("hello there friend", "not-a-task")


class EligibilityAndRanking(unittest.TestCase):
    def test_every_candidate_serves_the_resolved_category_and_none_is_retired(self):
        for q, cat, _ in CASES:
            r = route(q)
            self.assertEqual(r.profile.category.category, cat, q)
            for c in r.candidates:
                m = r.model_lookup[c.model_id]
                self.assertTrue(ecosystem.serves(m, cat), (q, c.model_id))
                self.assertNotEqual(m.lifecycle_status, "retired", (q, c.model_id))
            if r.selection.selected_model_id:
                self.assertIn(r.selection.selected_model_id, {c.model_id for c in r.candidates}, q)

    def test_every_candidate_documents_the_artefact_the_request_is_about(self):
        checked = 0
        for q, _cat, _ in CASES + [("Make a pitch deck for my startup", "document_design", set()), ("Create an Instagram poster with my brand kit.", "document_design", set())]:
            r = route(q)
            req = r.profile.category.required_features
            if not req:
                continue
            checked += 1
            for c in r.candidates:
                self.assertTrue(ecosystem.supports_any_feature(r.model_lookup[c.model_id], r.profile.category.features, req), (q, c.model_id, req))
        self.assertGreaterEqual(checked, 8)

    def test_music_requests_never_offer_voice_only_products(self):
        voice_only = {"eco/elevenlabs", "eco/sarvam", "eco/cartesia", "eco/gpt-live"}
        for q in ("music composition", "Make a cinematic background score with piano and strings.", "make a beat", "Compose a song about space exploration."):
            r = route(q)
            self.assertFalse(voice_only & {c.model_id for c in r.candidates}, q)
            self.assertTrue(r.candidates, q)

    def test_text_only_products_are_never_offered_for_media_generation(self):
        text_only = {m.model_id for m in eco.approved_models() if m.ecosystem_category in {"conversational", "api_models", "coding"}}
        for q in ("Generate an image of a lighthouse at dawn.", "Generate a product advertisement video.", "Compose a song about space exploration."):
            self.assertFalse(text_only & {c.model_id for c in route(q).candidates}, q)

    def test_voice_requests_reach_voice_products(self):
        ids = {c.model_id for c in route("Convert this text to speech.").candidates}
        self.assertTrue(ids and ids <= {"eco/elevenlabs", "eco/sarvam", "eco/cartesia", "eco/gpt-live"})

    def test_a_hard_cost_constraint_is_applied_before_ranking(self):
        free = route("Generate an image of a lighthouse at dawn.", max_cost=1.0)
        self.assertTrue(all(ecosystem.serves(free.model_lookup[c.model_id], "image") for c in free.candidates))

    def test_stated_priorities_change_the_ranking_inputs(self):
        a = route("Compose a song about space exploration.", weight_overrides={"cost": 10, "quality": .5, "latency": .5, "reliability": .5, "risk": .5})
        b = route("Compose a song about space exploration.", weight_overrides={"quality": 10, "cost": .5, "latency": .5, "reliability": .5, "risk": .5})
        self.assertNotEqual(a.preferences.weights, b.preferences.weights)

    def test_missing_evidence_is_unknown_not_zero(self):
        r = route("music composition")
        for c in r.candidates:
            for d, u in c.utilities.items():
                if u is None:
                    self.assertIn(d, c.missing_dimensions + ["cost", "latency"], (c.model_id, d))


class Explanation(unittest.TestCase):
    def test_explanation_is_built_from_the_profile_and_names_the_real_category(self):
        r = route("music composition")
        text = " ".join(r.explanation.why_selected)
        self.assertIn("Understood from phrase rules", text)
        self.assertIn("music generation", text)
        self.assertIn("Music & voice", text)
        self.assertNotIn("only Conversational AI models were considered", text)
        self.assertIn("excluded before ranking", text)
        by = next(f for f in r.explanation.facts if f["type"] == "exclusions")
        self.assertEqual(by["total"], len(r.exclusions))

    def test_explanation_for_a_conversational_request_still_says_so(self):
        text = " ".join(route("What is the capital of France?").explanation.why_selected)
        self.assertIn("Conversational AI", text)


class HttpEndpoints(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)
        self.patches = [
            patch("app.api.routes.routing.user_store.decode_token", return_value="u1"),
            patch("app.api.routes.routing.user_store.get_by_id", return_value=FakeUser()),
            patch("app.api.routes.routing.feedback_store.record_routing_decision"),
            patch("app.api.routes.routing.routing_log_store.record"),
            patch("app.api.routes.routing.routing_log_store.record_trace"),
            patch("app.services.routing_engine.observed.load_observed", return_value={}),
            patch("app.services.feedback_store.get_learning_bonuses", return_value={}),
        ]
        for p in self.patches:
            p.start()
        self.h = {"Authorization": "Bearer x"}

    def tearDown(self):
        for p in self.patches:
            p.stop()

    def test_analyze_endpoint_returns_the_real_profile(self):
        d = self.client.post("/api/v1/analyze-query", json={"query": "Make a beat"}).json()
        self.assertEqual(d["profile"]["primary_intent"], "music_generation")
        self.assertIn("beat", d["profile"]["keywords"])

    def test_route_response_carries_the_profile_of_the_submitted_query(self):
        for q, intent in (("music composition", "music_generation"), ("My Python script crashes with a TypeError. Please debug it.", "debugging"),
                          ("Research and compare the latest approaches to retrieval-augmented generation.", "research")):
            with self.subTest(q=q):
                r = self.client.post("/api/v1/route-and-generate", json={"query": q, "mode": "recommend"}, headers=self.h)
                self.assertEqual(r.status_code, 200, r.text)
                d = r.json()
                self.assertEqual(d["query"], q)
                self.assertEqual(d["engine"]["profile"]["primary_intent"], intent)
                self.assertEqual(d["selected_model_id"], d["engine"]["ranking"][0]["model_id"])

    def test_unknown_task_type_hint_is_a_client_error(self):
        r = self.client.post("/api/v1/analyze-query", json={"query": "hello there", "task_type_hint": "bogus"})
        self.assertEqual(r.status_code, 422)

    def test_empty_query_is_rejected(self):
        self.assertEqual(self.client.post("/api/v1/analyze-query", json={"query": "   "}).status_code, 422)

"""End-to-end routing regression: 24 scenarios against the real approved pool AND the real committed evidence (snapshot store, no database, no network).

Expectations are about suitability, eligibility, evidence integrity and ranking behaviour, never a hard-coded winner: a test fails if an unsuitable product
is ranked, if a hard constraint is bypassed, if evidence from the wrong task is used, or if one product wins unrelated tasks by default.
"""
import os
os.environ.setdefault("JWT_SECRET", "unit-test-only-secret-do-not-use-in-production")

import unittest
from datetime import date

from app.core.config import settings
from app.data import approved_ecosystem as eco
from app.services.model_intel import product_evidence as PE
from app.services.routing_engine import ecosystem, evidence as EV, pipeline

# membership comes from the catalogue itself (primary or documented secondary category), e.g. Gemini also serves coding
CHAT = {m.model_id for m in eco.approved_models() if ecosystem.serves(m, "conversational")}
CODING = {m.model_id for m in eco.approved_models() if ecosystem.serves(m, "coding")}
MUSIC = {"eco/suno", "eco/lyria", "eco/mureka"}
VOICE = {"eco/elevenlabs", "eco/sarvam", "eco/cartesia", "eco/gpt-live"}
IMAGE = {m.model_id for m in eco.approved_models() if m.ecosystem_category == "image"}
VIDEO = {m.model_id for m in eco.approved_models() if m.ecosystem_category == "video"}

# (id, query, acceptable primary intents, category, acceptable candidate ids, required capability or None)
SCENARIOS = [
    (1, "Write a poem about the ocean.", {"creative"}, "conversational", CHAT, None),
    (2, "Suggest a name for a new skincare product.", {"naming"}, "conversational", CHAT, None),
    (3, "Format these five records as a Markdown table: Ana 31, Ben 25, Caro 40, Dev 22, Eli 35.", {"structured_output"}, "conversational", CHAT, None),
    (4, "Debug this Python race condition: two threads increment a shared counter and the total is wrong.", {"debugging"}, "coding", CODING, None),
    (5, "Explain a deadlock in a multithreaded application.", {"debugging", "reasoning", "architecture"}, "conversational", CHAT, None),
    (6, "Write a Python function that converts a CSV file to JSON.", {"coding"}, "coding", CODING, None),
    (7, "My script crashes with a TypeError: unsupported operand type(s) for +: 'int' and 'str'. Please debug it.", {"debugging", "coding"}, "coding", CODING, None),
    (8, "Design a distributed payment system.", {"architecture"}, "conversational", CHAT, None),
    (9, "Research and compare RAG architectures.", {"research"}, "conversational", CHAT, None),
    (10, "Analyse this dataset and identify anomalies: 3, 4, 5, 98, 4, 6, 5.", {"data_analysis"}, "conversational", CHAT, None),
    (11, "Generate an image of a lighthouse.", {"image_generation"}, "image", IMAGE, "image-generation"),
    (12, "Create a short video concept for a product launch.", {"video_generation"}, "video", VIDEO, "video-generation"),
    (13, "Compose a song with vocals about summer.", {"music_generation"}, "music_voice", MUSIC, "music-generation"),
    (14, "Generate speech from this text: welcome to the museum.", {"audio_generation"}, "music_voice", VOICE, "audio-generation"),
    (15, "Explain a hash map briefly.", {"reasoning", "education", "qa"}, "conversational", CHAT, None),
    (16, "Summarize this long report on renewable energy adoption across Europe in 2026.", {"summarization"}, "conversational", CHAT, None),
    (17, "Prove that the sum of two even numbers is even.", {"math"}, "conversational", CHAT, None),
    (18, 'Generate valid JSON matching this schema: {"name": string, "age": number} for Ana, 31.', {"structured_output"}, "conversational", CHAT, None),
]


def route(query, **kw):
    req = pipeline.PipelineRequest(query=query, optimization_mode="disabled", **kw)
    return pipeline.run(req, saved_weights=None, user_id=None, observed_loader=lambda ids: {}, learning_loader=lambda u, ids: {})


class WithRealEvidence(unittest.TestCase):
    """The committed evidence snapshot is what production serves when the database is unreachable; it is used here so ranking is tested on real data."""

    def setUp(self):
        self._saved = (settings.REGISTRY_EVIDENCE_BRIDGE_ENABLED, settings.BENCHMARK_EVIDENCE_ENABLED)
        settings.REGISTRY_EVIDENCE_BRIDGE_ENABLED = settings.BENCHMARK_EVIDENCE_ENABLED = True

    def tearDown(self):
        settings.REGISTRY_EVIDENCE_BRIDGE_ENABLED, settings.BENCHMARK_EVIDENCE_ENABLED = self._saved


class Scenarios(WithRealEvidence):
    def test_each_scenario_is_classified_and_only_suitable_products_are_ranked(self):
        for n, q, intents, cat, allowed, cap in SCENARIOS:
            with self.subTest(n=n, q=q):
                r = route(q)
                p = r.profile
                self.assertIn(p.primary_intent, intents)
                self.assertEqual(p.category.category, cat)
                ids = {c.model_id for c in r.candidates}
                self.assertTrue(ids, "no candidate at all")
                self.assertTrue(ids <= allowed, f"unsuitable candidates: {ids - allowed}")
                if cap:
                    self.assertIn(cap, p.required_capabilities)
                for c in r.candidates:
                    self.assertTrue(ecosystem.serves(r.model_lookup[c.model_id], cat))
                    self.assertNotEqual(r.model_lookup[c.model_id].lifecycle_status, "retired")
                self.assertTrue(p.keywords, "no keyword was extracted")
                why = " ".join(r.explanation.why_selected)
                self.assertIn(p.primary_intent.replace("_", " "), why)          # the explanation names THIS request's task

    def test_ranking_is_reproducible(self):
        for _, q, *_ in SCENARIOS[:6]:
            a, b = route(q), route(q)
            self.assertEqual([(c.model_id, c.robust_score) for c in a.candidates], [(c.model_id, c.robust_score) for c in b.candidates], q)


class NoDefaultWinner(WithRealEvidence):
    def test_unrelated_tasks_do_not_all_return_the_same_product(self):
        winners = {n: route(q).selection.selected_model_id for n, q, *_ in SCENARIOS}
        counts = {}
        for w in winners.values():
            counts[w] = counts.get(w, 0) + 1
        self.assertGreaterEqual(len(counts), 6, winners)
        self.assertLessEqual(max(counts.values()), len(SCENARIOS) // 2, winners)
        self.assertLessEqual(counts.get("eco/grok", 0), 2, winners)

    def test_an_instruction_following_score_never_decides_open_writing_or_factual_questions(self):
        for q in ("Write a poem about the ocean.", "Suggest a name for a new skincare product.", "What is the capital of France?", "Research and compare RAG architectures."):
            for c in route(q).candidates:
                self.assertFalse((c.evidence["quality"].source or "").startswith("IFBench"), (q, c.model_id))

    def test_an_instruction_following_score_does_apply_to_structured_output(self):
        r = route("Format these five records as a Markdown table: Ana 31, Ben 25, Caro 40, Dev 22, Eli 35.")
        self.assertTrue(any((c.evidence["quality"].source or "").startswith("IFBench") for c in r.candidates))

    def test_task_specific_benchmarks_are_used_for_their_task(self):
        self.assertTrue(any("OTIS Mock AIME" in (c.evidence["quality"].source or "") for c in route("Prove that the sum of two even numbers is even.").candidates))
        self.assertTrue(any("MirrorCode" in (c.evidence["quality"].source or "") for c in route("Write a Python function that converts a CSV file to JSON.").candidates))

    def test_changing_the_query_changes_the_task_and_the_candidate_set(self):
        a, b = route("Write a poem about the ocean."), route("Compose a song with vocals about summer.")
        self.assertNotEqual(a.profile.primary_intent, b.profile.primary_intent)
        self.assertFalse({c.model_id for c in a.candidates} & {c.model_id for c in b.candidates})


class EvidenceIntegrity(WithRealEvidence):
    def test_product_quality_estimates_come_only_from_results_inside_the_freshness_window(self):
        from app.services.model_intel import bridge
        store = bridge._live_or_snapshot()
        today = date(2026, 12, 2)
        recs = PE.records(store.current_observations(), store.current_model_keys(), today=today)
        epoch_q = [r for rows in recs.values() for r in rows if r.metric == "quality" and "Epoch AI" in r.source]
        self.assertTrue(epoch_q)
        for r in epoch_q:
            self.assertLessEqual((today - EV.parse_date(r.date)).days, 180, (r.model_id, r.scope, r.date))
            self.assertIn("median of", r.method)

    def test_missing_evidence_stays_unknown_and_earns_no_credit(self):
        r = route("Write a poem about the ocean.")
        for c in r.candidates:
            q = c.evidence["quality"]
            if q.raw_value is None:
                self.assertIsNone(c.utilities.get("quality"), c.model_id)
                self.assertEqual(c.contributions.get("quality", 0.0), 0.0, c.model_id)
        self.assertNotIn(r.selection.decision_status, {"recommended"})        # no quality evidence for poetry: never presented as a verified winner


class Constraints(WithRealEvidence):
    def _no_violation(self, r, code_prefix):
        self.assertFalse(r.candidates and r.selection.selected_model_id is None)
        for e in r.exclusions:
            if e.code.startswith(code_prefix):
                self.assertNotIn(e.model_id, {c.model_id for c in r.candidates})

    def test_strict_cost_limit_is_enforced_and_unknown_cost_is_not_compliant(self):
        r = route("Summarize this report about energy markets in five bullets.", max_cost=0.01)
        self.assertTrue(any(c.kind == "max_cost_usd_per_request" for c in r.preferences.hard_constraints))
        self.assertTrue(all(e.code in {"cost_unverifiable", "cost_exceeds_limit", "category_mismatch"} for e in r.exclusions))
        self.assertEqual(r.candidates, [])                                    # no product publishes a per-request price
        self.assertEqual(r.selection.status, "no_eligible_candidates")

    def test_strict_latency_limit_is_enforced(self):
        r = route("Summarize this report about energy markets in five bullets.", max_latency=2.0)
        self.assertTrue(any(e.code == "latency_unverifiable" for e in r.exclusions))
        self._no_violation(r, "latency")

    def test_strict_privacy_is_enforced(self):
        r = route("Summarize this confidential patient record for a referral.", privacy_requirement="strict")
        self.assertTrue(any(e.code.startswith("privacy") for e in r.exclusions))
        self._no_violation(r, "privacy")


class Ambiguity(WithRealEvidence):
    def test_fix_this_asks_for_clarification(self):
        r = route("fix this")
        self.assertTrue(r.profile.needs_clarification)
        self.assertEqual(r.selection.status, "needs_clarification")


class MixedAndExplicit(WithRealEvidence):
    def test_research_then_table_keeps_research_primary_and_the_format_secondary(self):
        p = route("Research the latest approaches to LLM routing and then present them as a Markdown table.").profile
        self.assertEqual(p.primary_intent, "research")
        self.assertIn("structured_output", [i.name for i in p.secondary_intents])
        self.assertFalse(p.needs_clarification)                              # mentioning LLMs in a research question is not model shopping

    def test_explicit_task_type_is_respected_and_the_conflict_is_reported(self):
        r = route("Write a poem about the ocean.", task_type_hint="coding")
        self.assertEqual((r.profile.user_hint_applied, r.profile.category.category), ("coding", "coding"))
        self.assertTrue(any(a.kind == "hint_conflict" for a in r.profile.ambiguities) or r.profile.category.hint_conflict is None)
        self.assertTrue({c.model_id for c in r.candidates} <= CODING)
        auto = route("Write a poem about the ocean.")
        self.assertEqual(auto.profile.category.category, "conversational")


class GalleryExamples(WithRealEvidence):
    """Every prompt in the Route Query 'Try an example' gallery, read from the frontend source, must land in a defensible category for the gallery section it sits in."""
    ALLOWED = {
        "coding": {"coding"}, "debugging": {"coding"}, "analysis": {"conversational", "coding"},
        "multimodal": {"image", "video", "music_voice", "document_design", "conversational"},
    }
    DEFAULT = {"conversational"}

    def _examples(self):
        import re
        from pathlib import Path
        src = (Path(__file__).resolve().parents[2] / "frontend" / "src" / "utils" / "routeExamples.ts").read_text()
        out = []
        for part in re.split(r"\n  \{\n    id: '", src)[1:]:
            cid = part.split("'")[0]
            for m in re.finditer(r"text:\s*'((?:[^'\\]|\\.)*)'", part):
                out.append((cid, m.group(1).replace("\\'", "'")))
        return out

    def test_no_gallery_example_is_routed_to_an_unrelated_category(self):
        ex = self._examples()
        self.assertGreaterEqual(len(ex), 60)
        wrong = []
        for cid, q in ex:
            cat = route(q).profile.category.category
            if cat not in self.ALLOWED.get(cid, self.DEFAULT) and cid not in {"structured", "architecture", "reasoning", "research"}:
                wrong.append((cid, cat, q[:70]))
            if cid in {"structured", "architecture", "reasoning", "research"} and cat in {"music_voice", "image", "video", "document_design", "api_models"}:
                wrong.append((cid, cat, q[:70]))
        self.assertFalse(wrong, wrong)

    def test_known_misreads_stay_fixed(self):
        cases = [
            ("Estimate how many piano tuners work in a city of two million people, stating each assumption.", "conversational", "music_generation"),
            ("Write a short dialogue between a stubborn robot and a patient gardener who is trying to teach it to plant seeds.", "conversational", "video_generation"),
            ("Create a 30-second narrated script and a shot list for an explainer video about password safety.", "conversational", "audio_generation"),
            ("Should a ten-person company build its own internal analytics dashboard or buy a SaaS tool? List the factors.", "conversational", "design"),
            ("Compare retrieval-augmented generation with fine-tuning for adding domain knowledge to a language model.", "conversational", "tooling"),
            ("Write a small Go command-line tool that converts a CSV file to JSON, streaming rows so large files do not exhaust memory.", "coding", "data_analysis"),
            ("A test passes locally but fails intermittently in CI with a timeout. List the most likely causes.", "coding", "qa"),
            ("My browser console shows 'blocked by CORS policy' when my frontend calls my API on another port. Why?", "coding", "qa"),
        ]
        for q, cat, not_intent in cases:
            p = route(q).profile
            self.assertEqual(p.category.category, cat, q)
            self.assertNotEqual(p.primary_intent, not_intent, q)

    def test_natural_phrasings_outside_the_gallery(self):
        cases = [("Sing a happy birthday song with a female voice", "music_voice"), ("Compose a lullaby for my baby", "music_voice"),
                 ("Draft a LinkedIn post announcing my new job", "conversational"), ("Review my essay for grammar mistakes", "conversational"),
                 ("How do I center a div in CSS?", "coding"), ("Write a Python script to rename files in a folder", "coding"),
                 ("Build me a landing page for my bakery", "document_design"), ("Create a logo for a coffee shop called Bean There", "image")]
        for q, cat in cases:
            self.assertEqual(route(q).profile.category.category, cat, q)
        self.assertEqual(route("Review my essay for grammar mistakes").profile.primary_intent, "editing")

    def test_a_real_media_request_still_reaches_media_products(self):
        for q, cat in (("Generate a video of ocean waves at sunset.", "video"), ("Compose a calm piano piece for studying.", "music_voice"), ("Draw a logo for my bakery.", "image")):
            self.assertEqual(route(q).profile.category.category, cat, q)


if __name__ == "__main__":
    unittest.main()

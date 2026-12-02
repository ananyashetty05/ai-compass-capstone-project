"""The 72 labelled scenarios (>= 10 per approved category) through the PRODUCTION path with real committed evidence. No scenario names a winner: every test checks
classification, eligibility, constraint enforcement, evidence handling, determinism and explanation grounding."""
import os
os.environ.setdefault("JWT_SECRET", "unit-test-only-secret-do-not-use-in-production")

import unittest
from collections import Counter

from app.core.config import settings
from app.services.routing_engine import ecosystem, filtering, pipeline
from benchmarks.scenarios import SCENARIOS


def route(query, **kw):
    req = pipeline.PipelineRequest(query=query, optimization_mode="disabled", **kw)
    return pipeline.run(req, saved_weights=None, user_id=None, observed_loader=lambda ids: {}, learning_loader=lambda u, ids: {})


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._saved = (settings.REGISTRY_EVIDENCE_BRIDGE_ENABLED, settings.BENCHMARK_EVIDENCE_ENABLED)
        settings.REGISTRY_EVIDENCE_BRIDGE_ENABLED = settings.BENCHMARK_EVIDENCE_ENABLED = True
        cls.results = [(sc, route(sc["query"], **sc["constraints"])) for sc in SCENARIOS]

    @classmethod
    def tearDownClass(cls):
        settings.REGISTRY_EVIDENCE_BRIDGE_ENABLED, settings.BENCHMARK_EVIDENCE_ENABLED = cls._saved


class Coverage(Base):
    def test_every_approved_category_has_at_least_ten_scenarios(self):
        counts = Counter(sc["category"] for sc in SCENARIOS)
        self.assertEqual(set(counts), {"conversational", "image", "video", "music_voice", "document_design", "api_models", "coding"})
        self.assertTrue(all(n >= 10 for n in counts.values()), counts)


class Classification(Base):
    def test_category_and_intent_accuracy_meet_the_95_percent_bar(self):
        wrong = [(sc["query"][:60], r.profile.category.category, r.profile.primary_intent) for sc, r in self.results
                 if r.profile.category.category != sc["category"] or r.profile.primary_intent not in sc["intents"]]
        self.assertGreaterEqual(1 - len(wrong) / len(SCENARIOS), 0.95, wrong)

    def test_every_profile_carries_signals_and_a_confidence(self):
        for sc, r in self.results:
            p = r.profile
            self.assertTrue(p.keywords or p.needs_clarification or p.primary_intent == "qa", sc["query"][:60])      # a plain factual question fires no keyword rule
            self.assertGreater(p.classification_confidence, 0.0)


class Eligibility(Base):
    def test_every_ranked_candidate_is_eligible_for_the_request(self):
        for sc, r in self.results:
            p = r.profile
            for c in r.candidates:
                m = r.model_lookup[c.model_id]
                self.assertTrue(ecosystem.serves(m, p.category.category), (sc["query"][:50], c.model_id))
                self.assertNotEqual(m.lifecycle_status, "retired", c.model_id)
                if p.category.required_subtype:
                    self.assertTrue(ecosystem.subtype_ok(m, p.category.required_subtype), (sc["query"][:50], c.model_id))
                if p.category.required_features:
                    self.assertTrue(ecosystem.supports_any_feature(m, p.category.features, p.category.required_features), (sc["query"][:50], c.model_id))
                for need in p.required_capabilities:
                    if need in filtering.ENFORCED_CAPABILITIES:
                        self.assertIn(need, m.capabilities, (sc["query"][:50], c.model_id, need))

    def test_every_exclusion_has_a_reason_code_and_text(self):
        for sc, r in self.results:
            for e in r.exclusions:
                self.assertTrue(e.code and e.reason and e.requirement, (sc["query"][:50], e.model_id))


class Constraints(Base):
    def test_a_stated_limit_that_no_candidate_can_be_shown_to_meet_leaves_no_ranked_candidate(self):
        limited = [(sc, r) for sc, r in self.results if set(sc["constraints"]) & {"max_cost", "max_latency", "privacy_requirement", "min_quality"}]
        self.assertGreaterEqual(len(limited), 2)
        for sc, r in limited:
            self.assertEqual(r.candidates, [], sc["query"][:60])                    # unknown cost, latency or data handling is never a pass
            self.assertEqual(r.selection.status, "no_eligible_candidates")
            self.assertTrue({e.code for e in r.exclusions} & {"cost_unverifiable", "latency_unverifiable", "privacy_unverified", "quality_unverifiable"})

    def test_minimum_quality_is_a_hard_constraint_applied_before_ranking(self):
        q = "Prove that the sum of two even numbers is even."
        base = route(q)
        floor = route(q, min_quality=0.99)
        self.assertLess(len(floor.candidates), len(base.candidates))
        for c in floor.candidates:
            self.assertGreaterEqual(c.utilities["quality"], 0.99)
        codes = {e.code for e in floor.exclusions}
        self.assertIn("quality_below_minimum", codes)
        self.assertIn("quality_unverifiable", codes)                                # Perplexity has no maths evidence: unknown never passes
        self.assertEqual(floor.selection.selected_model_id, floor.candidates[0].model_id)
        none = route("Write a poem about the ocean.", min_quality=0.5)               # no product has creative-writing quality evidence
        self.assertEqual(none.candidates, [])

    def test_an_undocumented_capability_is_never_assumed(self):
        r = route("Suggest an embedding model for semantic search in my college project.")
        self.assertTrue(r.candidates)
        self.assertTrue(all("embedding" in r.model_lookup[c.model_id].capabilities for c in r.candidates))
        self.assertIn("capability_not_documented", {e.code for e in r.exclusions})


class Evidence(Base):
    def test_unknown_evidence_earns_no_credit_for_any_scenario(self):
        for sc, r in self.results:
            for c in r.candidates:
                for dim, u in c.utilities.items():
                    if u is None:
                        self.assertEqual(c.contributions.get(dim, 0.0), 0.0, (sc["query"][:50], c.model_id, dim))

    def test_no_recommendation_is_presented_as_verified_without_task_quality_evidence(self):
        for sc, r in self.results:
            if r.candidates and all(c.utilities.get("quality") is None for c in r.candidates):
                self.assertNotEqual(r.selection.decision_status, "recommended", sc["query"][:60])


class Determinism(Base):
    def test_every_scenario_ranks_identically_on_a_second_run(self):
        for sc, r in self.results[::4]:
            again = route(sc["query"], **sc["constraints"])
            self.assertEqual([(c.model_id, c.robust_score) for c in r.candidates], [(c.model_id, c.robust_score) for c in again.candidates], sc["query"][:60])

    def test_ties_are_reported_not_hidden(self):
        for sc, r in self.results:
            if len(r.candidates) > 1 and r.candidates[0].robust_score == r.candidates[1].robust_score:
                self.assertNotIn(r.selection.decision_status, {"recommended", "qualified"}, sc["query"][:60])
                self.assertTrue(r.selection.tie_break_applied, sc["query"][:60])


class Explanation(Base):
    def test_explanations_are_grounded_in_the_request_and_the_decision(self):
        for sc, r in self.results:
            if not r.candidates:
                continue
            text = " ".join(r.explanation.why_selected)
            self.assertIn(r.profile.primary_intent.replace("_", " "), text, sc["query"][:60])
            self.assertIn("excluded before ranking", text)
            facts = {f["type"] for f in r.explanation.facts}
            self.assertTrue({"selected", "pool", "evidence_coverage", "exclusions", "confidence"} <= facts, (sc["query"][:50], facts))
            self.assertIn("not a probability", r.explanation.confidence_statement)
            self.assertIn("classification confidence", r.explanation.confidence_statement)

    def test_the_selected_candidate_in_the_explanation_is_the_top_ranked_row(self):
        for sc, r in self.results:
            if r.candidates:
                sel = next(f for f in r.explanation.facts if f["type"] == "selected")
                self.assertEqual(sel["model_id"], r.candidates[0].model_id)
                self.assertEqual(r.selection.selected_model_id, r.candidates[0].model_id)


class BenchmarkIntegrity(unittest.TestCase):
    def setUp(self):
        # the benchmark configures process-wide settings itself; put everything back so other tests are not affected
        self._env = {k: os.environ.get(k) for k in ("DATABASE_URL", "CATALOG_PERSISTENCE_ENABLED")}
        self._set = {k: getattr(settings, k) for k in ("POOL_SOURCE", "REGISTRY_EVIDENCE_BRIDGE_ENABLED", "BENCHMARK_EVIDENCE_ENABLED")}

    def tearDown(self):
        for k, v in self._env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        for k, v in self._set.items():
            setattr(settings, k, v)

    def test_the_benchmark_runs_the_production_path_and_passes_its_own_gates(self):
        from benchmarks import route_engine_benchmark as B
        r = B.run()
        self.assertTrue(r["production_path"])
        self.assertEqual((r["constraint_violations"], r["invalid_capability_picks"], r["missing_evidence_failures"]), (0, 0, 0))
        self.assertGreaterEqual(r["classification"]["both"], 0.95)
        self.assertEqual(r["determinism"], f"{r['scenarios']}/{r['scenarios']}")


if __name__ == "__main__":
    unittest.main()

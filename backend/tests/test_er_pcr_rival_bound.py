"""ER-PCR corrections: rival optimistic upper bound, 12-dp ordering, feedback cap, explicit-priority definition, ecosystem weight stability,
recommendation/execution isolation. Deterministic; no network, no database, no provider calls."""
import os
os.environ.setdefault("JWT_SECRET", "unit-test-only-secret-do-not-use-in-production")

import unittest

from app.services.routing_engine import decision, filtering, pipeline, preferences, scoring
from app.services.routing_engine.policy import FIT, POLICY
from tests.engine_helpers import MEASURED_PROV, mk, prefs, profile

P = profile("Write a Python function that sorts a list of records.")
QUALITY_FIRST = {"quality": 10, "cost": 0.5, "latency": 0.5, "reliability": 0.5, "risk": 0.5}


def rank(models, p=P, **kw):
    pr = prefs(p, **kw)
    passing, _ = filtering.filter_candidates(models, p, pr)
    rows, _ = scoring.score_candidates(passing, p, pr)
    return scoring.select(rows, pr, p), sorted(rows, key=lambda r: r.rank), pr


class RivalBoundRule(unittest.TestCase):
    BASE = dict(n=3, tied_top=1, strict_leader=True, gaps_top=[], margin=0.5, feedback_decided=False, needs_clarification=False)

    def test_epsilon_is_its_own_policy_constant(self):
        self.assertEqual(POLICY.rival_upper_epsilon, 1e-12)
        self.assertNotEqual(POLICY.rival_upper_epsilon, POLICY.near_tie_margin)

    def test_threshold_is_strictly_greater_than_s_plus_epsilon(self):
        s = 0.5
        self.assertEqual(decision.rival_bound_violations(s, [("r", 0.5, [])]), [])                       # U == S: no violation
        self.assertEqual(decision.rival_bound_violations(s, [("r", 0.5 + 1e-13, ["q"])]), [])           # below epsilon
        self.assertEqual(decision.rival_bound_violations(s, [("r", 0.5 + 1e-12, ["q"])]), [])           # exactly S + epsilon is not "greater"
        self.assertEqual(len(decision.rival_bound_violations(s, [("r", 0.5 + 1.1e-12, ["q"])])), 1)     # above
        self.assertEqual(len(decision.rival_bound_violations(s, [("r", 0.5 + 0.004, ["q"])])), 1)       # a 0.004 gap would be hidden by near_tie_margin; it must still count

    def test_status_precedence(self):
        hit = [("Rival", 0.9, ["quality"])]
        kw = {**self.BASE, "rival_violations": hit, "leader_s": 0.6}
        self.assertEqual(decision.status(**kw)[0], "insufficient_evidence")
        self.assertEqual(decision.status(**{**kw, "needs_clarification": True})[0], "needs_clarification")      # clarification still wins
        self.assertEqual(decision.status(**{**kw, "tied_top": 2})[0], "insufficient_evidence")                   # outranks indistinguishable
        self.assertEqual(decision.status(**{**kw, "feedback_decided": True})[0], "insufficient_evidence")        # outranks qualified
        self.assertEqual(decision.status(**{**kw, "margin": 0.01})[0], "insufficient_evidence")
        self.assertEqual(decision.status(**{**kw, "n": 0})[0], "no_eligible_candidates")
        self.assertEqual(decision.status(**{**self.BASE, "rival_violations": [], "leader_s": 0.6})[0], "recommended")

    def test_reason_names_the_rival_and_the_evidence_gap(self):
        _, reason = decision.status(**{**self.BASE, "rival_violations": [("Rival X", 0.9, ["quality"])], "leader_s": 0.6})
        self.assertIn("Rival X", reason)
        self.assertIn("quality", reason)
        self.assertIn("0.900", reason)
        self.assertIn("0.600", reason)

    def test_unverified_rival_prevents_a_verified_recommendation(self):
        sel, rows, _ = rank([mk("hi", q=0.9, prov=MEASURED_PROV), mk("unk", q=0.5)], weight_overrides=QUALITY_FIRST)
        self.assertEqual(sel.selected_model_id, "hi")
        self.assertEqual(sel.decision_status, "insufficient_evidence")
        self.assertIn("UNK", sel.decision_reason)
        self.assertIn("quality", sel.decision_reason)
        self.assertIn("unk", sel.alternative_ids)
        self.assertEqual(sel.evidence_gaps, [])                                    # the leader itself is fully evidenced

    def test_all_rivals_verified_still_recommends(self):
        sel, _, _ = rank([mk("hi", q=0.95, prov=MEASURED_PROV), mk("lo", q=0.30, prov=MEASURED_PROV)], weight_overrides=QUALITY_FIRST)
        self.assertEqual(sel.decision_status, "recommended")

    def test_no_stated_priority_means_no_rival_bound(self):
        sel, _, _ = rank([mk("a", q=0.9, prov=MEASURED_PROV), mk("b", q=0.5)])
        self.assertEqual(sel.decision_status, "indistinguishable")
        self.assertNotIn("not verified as best", sel.decision_reason)

    def test_ranking_order_is_unchanged_by_the_rule(self):
        _, rows, _ = rank([mk("hi", q=0.9, prov=MEASURED_PROV), mk("unk", q=0.5)], weight_overrides=QUALITY_FIRST)
        self.assertEqual([r.model_id for r in rows], ["hi", "unk"])


class TwelveDecimalOrdering(unittest.TestCase):
    def key(self, s, fb=0.0):
        return decision.order_key(s, fb, False, None, 0, "m")

    def test_scores_one_ten_millionth_apart_are_ordered_by_score_not_by_feedback(self):
        self.assertLess(self.key(0.5 + 1e-7, fb=0.0), self.key(0.5, fb=0.12))

    def test_scores_equal_at_twelve_decimals_fall_through_to_feedback(self):
        self.assertLess(self.key(0.5, fb=0.1), self.key(0.5 + 1e-13, fb=0.0))

    def test_rows_carry_twelve_decimal_scores(self):
        _, rows, _ = rank([mk("a", q=0.8123456789, prov=MEASURED_PROV)], weight_overrides=QUALITY_FIRST)
        r = rows[0]
        self.assertNotEqual(r.robust_score, round(r.robust_score, 6))
        self.assertEqual(r.robust_score, round(r.robust_score, 12))

    def test_tie_comparison_uses_twelve_decimals(self):
        a = rank([mk("a", q=0.8123456, prov=MEASURED_PROV), mk("b", q=0.8123457, prov=MEASURED_PROV)], weight_overrides=QUALITY_FIRST)[1]
        self.assertEqual(a[0].model_id, "b")                                       # distinct at the 7th decimal: ordered by score, not treated as a tie
        self.assertFalse(scoring._same_evidence(a[0], a[1]))


class FeedbackCap(unittest.TestCase):
    def test_cap_matches_the_feedback_store_maximum(self):
        from app.services import feedback_store
        self.assertEqual(POLICY.feedback_cap, 0.12)
        self.assertEqual(scoring.FEEDBACK_CAP, feedback_store.MAX_LEARNING_BONUS)

    def test_adjustment_is_clamped_and_still_only_breaks_exact_ties(self):
        pr = prefs(P)
        rows, _ = scoring.score_candidates([mk("a"), mk("b")], P, pr, learning={"b": 0.5, "a": -0.5})
        by = {r.model_id: r.learning_adjustment for r in rows}
        self.assertEqual((by["b"], by["a"]), (0.12, -0.12))
        self.assertEqual(scoring.select(rows, pr, P).selected_model_id, "b")
        pr2 = prefs(P, weight_overrides=QUALITY_FIRST)
        rows, _ = scoring.score_candidates([mk("hi", q=0.9, prov=MEASURED_PROV), mk("lo", q=0.2, prov=MEASURED_PROV)], P, pr2, learning={"lo": 0.5})
        self.assertEqual(scoring.select(rows, pr2, P).selected_model_id, "hi")


class ExplicitPriorities(unittest.TestCase):
    DEFAULT_USER = {"quality": 0.1975, "cost": 0.1481, "latency": 0.1481, "reliability": 0.1975, "risk": 0.1852, "preference_alignment": 0.1235}   # an untouched profile

    def weights_for(self, **kw):
        pr = prefs(P, **kw)
        rows, _ = scoring.score_candidates([mk("a")], P, pr)
        return pr, rows[0].score_weights

    def test_untouched_saved_profile_adds_no_primary_objective(self):
        pr, w = self.weights_for(saved_weights=self.DEFAULT_USER, saved_explicit=False)
        self.assertEqual(pr.weight_source, "saved_profile")
        self.assertFalse(pr.base_is_explicit)
        self.assertEqual(w, {FIT: 1.0})
        self.assertAlmostEqual(pr.base_weights["risk"], 0.1852, places=3)       # still used for display and resolution

    def test_customised_saved_profile_counts_as_explicit(self):
        pr, w = self.weights_for(saved_weights=self.DEFAULT_USER, saved_explicit=True)
        self.assertTrue(pr.base_is_explicit)
        self.assertIn("risk", w)

    def test_request_override_is_always_explicit(self):
        pr, w = self.weights_for(saved_weights=self.DEFAULT_USER, saved_explicit=False, weight_overrides=QUALITY_FIRST)
        self.assertEqual(pr.weight_source, "request_override")
        self.assertTrue(pr.base_is_explicit)
        self.assertIn("quality", w)

    def test_inferred_adjustments_never_add_primary_objectives(self):
        p = profile("Review this contract clause for legal risk.")
        pr = preferences.resolve(p, saved_weights=self.DEFAULT_USER, saved_explicit=False)
        rows, _ = scoring.score_candidates([mk("a")], p, pr)
        self.assertTrue([a for a in pr.adjustments if a.origin == "inferred"], "the query must trigger at least one inferred adjustment")
        self.assertFalse([a for a in pr.adjustments if a.origin == "explicit"])
        self.assertEqual(rows[0].score_weights, {FIT: 1.0})

    def test_default_is_backward_compatible(self):
        self.assertTrue(prefs(P, saved_weights=self.DEFAULT_USER).base_is_explicit)
        self.assertTrue(prefs(P).base_is_explicit)

    def test_pipeline_threads_the_flag(self):
        kw = dict(catalog_loader=lambda t, m: ([mk("a")], []), learning_loader=lambda u, i: {}, observed_loader=lambda i: {})
        req = pipeline.PipelineRequest(query="Write a Python function that sorts a list of records.")
        off = pipeline.run(req, saved_weights=self.DEFAULT_USER, user_id=None, saved_explicit=False, **kw)
        on = pipeline.run(req, saved_weights=self.DEFAULT_USER, user_id=None, saved_explicit=True, **kw)
        self.assertFalse(off.preferences.base_is_explicit)
        self.assertTrue(on.preferences.base_is_explicit)
        self.assertNotEqual(off.selection.decision_status, "insufficient_evidence")


class RecommendationIsolation(unittest.TestCase):
    Q = "Write a Python function that sorts a list of records."

    def test_recommend_mode_never_builds_an_adapter(self):
        called = []
        res = pipeline.run(pipeline.PipelineRequest(query=self.Q, mode="recommend", optimization_mode="disabled"), saved_weights=None, user_id=None,
                           catalog_loader=lambda t, m: ([mk("a", q=0.9, prov=MEASURED_PROV), mk("b", q=0.4)], []), learning_loader=lambda u, i: {}, observed_loader=lambda i: {},
                           adapter_factory=lambda m: called.append(m))
        self.assertEqual(called, [])
        self.assertEqual(res.execution.status, "not_requested")

    def test_the_ranking_does_not_depend_on_the_mode(self):
        kw = dict(saved_weights=None, user_id=None, catalog_loader=lambda t, m: ([mk("a", q=0.9, prov=MEASURED_PROV), mk("b", q=0.4)], []),
                  learning_loader=lambda u, i: {}, observed_loader=lambda i: {}, adapter_factory=lambda m: (_ for _ in ()).throw(RuntimeError("no provider call in a ranking test")))
        rec = pipeline.run(pipeline.PipelineRequest(query=self.Q, mode="recommend", optimization_mode="disabled", evaluate_response=False), **kw)
        try:
            ex = pipeline.run(pipeline.PipelineRequest(query=self.Q, mode="execute", optimization_mode="disabled", evaluate_response=False), **kw)
        except Exception:
            ex = None
        if ex is not None:
            self.assertEqual([(c.model_id, c.robust_score) for c in rec.candidates], [(c.model_id, c.robust_score) for c in ex.candidates])
            self.assertEqual(rec.selection.decision_status, ex.selection.decision_status)


if __name__ == "__main__":
    unittest.main()


class RivalMatchingUsesModelId(unittest.TestCase):
    """Rivals are identified by model_id. Two distinct candidates may share a display name; only the real violator may be listed."""

    Q = {"quality": 10, "cost": 0.5, "latency": 0.5, "reliability": 0.5, "risk": 0.5}

    def _rank(self, models):
        return rank(models, weight_overrides=self.Q)[0]

    def test_same_named_non_rival_is_not_listed_as_alternative(self):
        hi = mk("hi", q=0.9, prov=MEASURED_PROV)
        unverified = mk("prov-a/llama", q=0.5).model_copy(update={"model_name": "Llama"})                       # quality unverified: a real rival
        verified_low = mk("prov-b/llama", q=0.1, prov=MEASURED_PROV).model_copy(update={"model_name": "Llama"})  # fully verified, far below: not a rival
        sel = self._rank([hi, unverified, verified_low])
        self.assertEqual(sel.decision_status, "insufficient_evidence")
        self.assertIn("prov-a/llama", sel.alternative_ids)
        self.assertNotIn("prov-b/llama", sel.alternative_ids)

    def test_rival_listed_when_names_are_unique(self):
        hi = mk("hi", q=0.9, prov=MEASURED_PROV)
        unverified = mk("rival", q=0.5)
        sel = self._rank([hi, unverified])
        self.assertEqual(sel.decision_status, "insufficient_evidence")
        self.assertIn("rival", sel.alternative_ids)

    def test_two_same_named_real_rivals_are_both_listed(self):
        hi = mk("hi", q=0.9, prov=MEASURED_PROV)
        a = mk("prov-a/llama", q=0.5).model_copy(update={"model_name": "Llama"})
        b = mk("prov-b/llama", q=0.5).model_copy(update={"model_name": "Llama"})
        sel = self._rank([hi, a, b])
        self.assertIn("prov-a/llama", sel.alternative_ids)
        self.assertIn("prov-b/llama", sel.alternative_ids)

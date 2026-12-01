"""ER-PCR corrections on the real approved ecosystem pool (module name selects POOL_SOURCE=approved): weight stability and recommendation-only isolation.
No network, no database, no provider calls."""
import os
os.environ.setdefault("JWT_SECRET", "unit-test-only-secret-do-not-use-in-production")

import unittest
from unittest.mock import patch

from app.data import product_facts
from app.services.ecosystem_evaluation import CASES
from app.services.routing_engine.policy import POLICY
from tests.test_approved_ecosystem import route


class EcosystemWeightStability(unittest.TestCase):
    def test_exact_tie_has_zero_margin_and_zero_stability(self):
        res = route("Create a cinematic video of a rainy city street.")
        self.assertEqual(res.selection.decision_status, "indistinguishable")
        self.assertEqual((res.selection.weight_margin, res.selection.weight_stability), (0.0, 0.0))

    def test_no_margin_means_no_stability_and_never_an_invented_one(self):
        res = route("Create an Instagram poster with my brand kit.")           # task fit is the only objective: no weight can move, no margin exists
        self.assertIsNone(res.selection.weight_margin)
        self.assertIsNone(res.selection.weight_stability)

    def test_stability_is_exactly_margin_over_safe_shift_wherever_a_margin_exists(self):
        seen = 0
        for c in CASES:
            s = route(c.query).selection
            if s.weight_margin is None:
                self.assertIsNone(s.weight_stability, c.id)
            else:
                seen += 1
                self.assertAlmostEqual(s.weight_stability, round(min(1.0, s.weight_margin / POLICY.safe_weight_shift), 3), places=3, msg=c.id)
        self.assertGreater(seen, 0)


class EcosystemIsolation(unittest.TestCase):
    def test_ecosystem_requests_are_forced_to_recommend_and_nothing_runs(self):
        res = route("Create an Instagram poster with my brand kit.", mode="execute")
        self.assertEqual(res.mode, "recommend")
        self.assertEqual(res.execution.status, "not_requested")

    def test_rival_bound_rule_applies_on_the_ecosystem_pool_without_changing_order(self):
        # Cost-first video request: Gemini Omni / Veo has no documented cost class (route held), so it is a real rival whose best case exceeds the leader's verified score.
        # Gemini Omni / Veo now has a verified access class, so the unverified state this rule is about is recreated for it alone.
        verified = product_facts.router_inputs
        with patch.object(product_facts, "router_inputs", lambda slug: {"dates": {}} if slug == "gemini-omni" else verified(slug)):
            res = route("Create a cinematic video of a rainy city street.", weight_overrides={"cost": 10, "quality": .5, "latency": .5, "reliability": .5, "risk": .5})
        self.assertEqual(res.selection.decision_status, "insufficient_evidence")
        self.assertIn("Gemini Omni", res.selection.decision_reason)
        self.assertIn("cost", res.selection.decision_reason)
        scores = [round(c.robust_score, 12) for c in res.candidates]
        self.assertEqual(scores, sorted(scores, reverse=True))


if __name__ == "__main__":
    unittest.main()

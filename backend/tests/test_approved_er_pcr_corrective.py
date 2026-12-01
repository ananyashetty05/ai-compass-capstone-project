"""Corrective phase (F-1) on the approved ecosystem pool: weight_stability is null exactly when no margin exists; the access-class proxy is untouched."""
import os
os.environ.setdefault("JWT_SECRET", "unit-test-only-secret-do-not-use-in-production")

import unittest

from app.services.ecosystem_evaluation import CASES
from app.services.routing_engine.policy import POLICY
from tests.test_approved_ecosystem import route


class EcosystemStabilityConsistency(unittest.TestCase):
    def test_null_stability_exactly_when_null_margin_over_all_27_queries(self):
        for c in CASES:
            s = route(c.query).selection
            self.assertEqual(s.weight_margin is None, s.weight_stability is None, c.id)

    def test_cost_first_requests_keep_the_same_rule(self):
        for c in CASES:
            s = route(c.query, weight_overrides={"cost": 10, "quality": .5, "latency": .5, "reliability": .5, "risk": .5}).selection
            self.assertEqual(s.weight_margin is None, s.weight_stability is None, c.id)

    def test_access_class_proxy_table_is_unchanged(self):
        self.assertEqual(dict(POLICY.access_class_utility), {"completely_free": 1.0, "self_hosted_open_weight": 1.0, "free_tier_limited": 0.75, "pay_as_you_go": 0.5, "paid_subscription": 0.3})


if __name__ == "__main__":
    unittest.main()

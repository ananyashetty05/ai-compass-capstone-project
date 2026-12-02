"""Approved ecosystem: Track A pricing classes are exactly the approved ones.
Module name selects POOL_SOURCE=approved. No network, no database, no provider calls."""
import os
os.environ.setdefault("JWT_SECRET", "unit-test-only-secret-do-not-use-in-production")

import unittest

from app.data import approved_ecosystem as eco
from app.data.evidence_records import RECORDS
from app.services.ecosystem_evaluation import CASES
from tests.test_approved_ecosystem import route

SCENARIOS = {
    "no stated priority": None,
    "cost first": {"cost": 10, "quality": .5, "latency": .5, "reliability": .5, "risk": .5},
    "quality first": {"quality": 10, "cost": .5, "latency": .5, "reliability": .5, "risk": .5},
    "latency first": {"latency": 10, "cost": .5, "quality": .5, "reliability": .5, "risk": .5},
}


class TrackAPricingClasses(unittest.TestCase):
    APPROVED = {"ai21": "pay_as_you_go", "lyria": "pay_as_you_go", "sarvam": "pay_as_you_go", "higgsfield": "paid_subscription",
                "cartesia": "free_tier_limited", "flux": "pay_as_you_go", "claude-code": "paid_subscription"}
    HELD = ("nano-banana", "gemini-omni", "codex", "gpt-live")

    def setUp(self):
        self.pricing = {e.slug: e.pricing for e in eco.POOL}

    def test_approved_classes_are_exactly_as_approved(self):
        for slug, cls in self.APPROVED.items():
            self.assertEqual(self.pricing[slug], cls, slug)

    def test_held_products_get_no_class(self):
        for slug in self.HELD:
            self.assertEqual(self.pricing[slug], "unknown", slug)

    def test_no_price_level_evidence_was_added(self):
        self.assertEqual(RECORDS, {})

    def test_cost_is_a_documented_class_not_a_price(self):
        m = {x.model_id: x for x in eco.approved_models()}["eco/cartesia"]
        self.assertEqual(m.pricing_category, "free_tier_limited")
        self.assertTrue(m.free_tier_available)
        self.assertEqual(m.metric_provenance["cost"], "curated_pricing_category")


if __name__ == "__main__":
    unittest.main()

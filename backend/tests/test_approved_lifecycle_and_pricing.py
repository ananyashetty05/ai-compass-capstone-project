"""Approved ecosystem: retired products stay on record but can never enter a new recommendation; Track A pricing classes are exactly the approved ones.
Module name selects POOL_SOURCE=approved. No network, no database, no provider calls."""
import os
os.environ.setdefault("JWT_SECRET", "unit-test-only-secret-do-not-use-in-production")

import unittest

from app.data import approved_ecosystem as eco
from app.data.evidence_records import RECORDS
from app.services.ecosystem_evaluation import CASES
from tests.test_approved_ecosystem import route

RETIRED_IDS = {"eco/dall-e-3", "eco/gpt-image-1", "eco/sora", "eco/amazon-q"}      # amazon-q: closed to new users 2026-05-15, removed by the project owner
SCENARIOS = {
    "no stated priority": None,
    "cost first": {"cost": 10, "quality": .5, "latency": .5, "reliability": .5, "risk": .5},
    "quality first": {"quality": 10, "cost": .5, "latency": .5, "reliability": .5, "risk": .5},
    "latency first": {"latency": 10, "cost": .5, "quality": .5, "reliability": .5, "risk": .5},
}


class RetiredProductsAreKeptButNeverRecommended(unittest.TestCase):
    def test_records_are_preserved_with_a_clear_retired_status(self):
        by_id = {m.model_id: m for m in eco.approved_models()}
        self.assertEqual(len(by_id), 37)                                            # nothing was removed
        for mid in RETIRED_IDS:
            m = by_id[mid]
            self.assertEqual(m.lifecycle_status, "retired", mid)
            self.assertFalse(m.routing_eligible, mid)
            self.assertFalse(m.comparison_eligible, mid)
            self.assertTrue(m.retires_at and m.lifecycle_reason and "https://" in m.lifecycle_reason, mid)
        for mid, m in by_id.items():
            if mid not in RETIRED_IDS:
                self.assertEqual(m.lifecycle_status, "active", mid)

    def test_retired_products_never_appear_in_any_recommendation_anywhere(self):
        for sc, overrides in SCENARIOS.items():
            for c in CASES:
                res = route(c.query, weight_overrides=overrides)
                sel = res.selection
                where = f"{sc}/{c.id}"
                self.assertNotIn(sel.selected_model_id, RETIRED_IDS, where)
                self.assertFalse(RETIRED_IDS & {x.model_id for x in res.candidates}, where)            # not ranked, so not a rival either
                self.assertFalse(RETIRED_IDS & set(sel.alternative_ids), where)
                codes = {(e.model_id, e.code) for e in res.exclusions}
                for mid in RETIRED_IDS:
                    self.assertIn(mid, {m for m, _ in codes}, where)                                    # always excluded
                    self.assertIn((mid, "lifecycle_excluded"), codes, where)                            # excluded for the stated reason

    def test_a_retired_product_cannot_trigger_the_rival_bound(self):
        # Before retirement Sora/GPT Image 1/DALL·E 3 (unknown cost) were rivals in these cost-first queries; they must not be named any more.
        for c in CASES:
            reason = route(c.query, weight_overrides=SCENARIOS["cost first"]).selection.decision_reason or ""
            for name in ("Sora", "GPT Image 1", "DALL·E 3"):
                self.assertNotIn(name, reason, c.id)


class TrackAPricingClasses(unittest.TestCase):
    APPROVED = {"ai21": "pay_as_you_go", "lyria": "pay_as_you_go", "sarvam": "pay_as_you_go", "higgsfield": "paid_subscription",
                "cartesia": "free_tier_limited", "flux": "pay_as_you_go", "claude-code": "paid_subscription"}
    HELD = ("nano-banana", "gemini-omni", "codex", "gpt-live")
    RETIRED = ("dall-e-3", "gpt-image-1", "sora")

    def setUp(self):
        self.pricing = {e.slug: e.pricing for e in eco.POOL}

    def test_approved_classes_are_exactly_as_approved(self):
        for slug, cls in self.APPROVED.items():
            self.assertEqual(self.pricing[slug], cls, slug)

    def test_held_and_retired_products_get_no_class(self):
        for slug in self.HELD + self.RETIRED:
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

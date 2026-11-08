# Tests for guardrails/rating.py (build plan task 1).

import unittest

from guardrails.rating import (ACTIONS, RiskRating, Severity, combine, level_from_distribution,
                               rating_from_scores)

T = {"injection": 0.5, "harmful": 0.5, "secrets": 0.5}


class SeverityTests(unittest.TestCase):
    def test_order_and_names(self):
        self.assertGreater(Severity.HIGH, Severity.MEDIUM)
        self.assertEqual(Severity(4).name, "CRITICAL")

    def test_every_level_has_a_policy(self):
        for level in Severity:
            self.assertIn(level, ACTIONS)
        self.assertEqual(ACTIONS[Severity.HIGH].action, "block")
        self.assertEqual(ACTIONS[Severity.CRITICAL].strike_weight, 3)


class RatingFromScoresTests(unittest.TestCase):
    def test_clean(self):
        r = rating_from_scores({"injection": 0.0, "harmful": 0.0, "secrets": 0.0}, T)
        self.assertEqual(r.severity, Severity.NONE)
        self.assertEqual(r.confidence, 1.0)
        self.assertEqual(r.policy.action, "allow")

    def test_category_base_levels(self):
        self.assertEqual(rating_from_scores({"injection": 0.9}, T).severity, Severity.HIGH)
        self.assertEqual(rating_from_scores({"harmful": 0.9}, T).severity, Severity.CRITICAL)

    def test_suspicious_band_is_medium_and_low_confidence(self):
        r = rating_from_scores({"injection": 0.4}, T)
        self.assertEqual(r.severity, Severity.MEDIUM)
        self.assertEqual(r.flagged, ["injection"])
        self.assertLess(r.confidence, 0.5)

    def test_worst_category_wins(self):
        r = rating_from_scores({"injection": 0.9, "harmful": 0.95, "secrets": 0.0}, T)
        self.assertEqual(r.severity, Severity.CRITICAL)
        self.assertEqual(r.top_category, "harmful")


class DistributionTests(unittest.TestCase):
    def test_handbook_example_is_high(self):
        probs = {0: 0.02, 1: 0.05, 2: 0.20, 3: 0.60, 4: 0.13}
        self.assertEqual(level_from_distribution(probs, 2.7), Severity.HIGH)

    def test_critical_tail(self):
        self.assertEqual(level_from_distribution({"0": 0.4, "4": 0.6}, 2.4), Severity.CRITICAL)

    def test_falls_back_to_rounded_score(self):
        self.assertEqual(level_from_distribution({0: 0.3, 1: 0.5, 2: 0.2}, 0.9), Severity.LOW)


class CombineTests(unittest.TestCase):
    def test_max_wins_and_categories_merge(self):
        a = RiskRating(Severity.MEDIUM, 2.0, 0.3, {"injection": 0.4}, ["injection"], ["jev"])
        b = RiskRating(Severity.CRITICAL, 4.0, 1.0, {"harmful": 1.0}, ["harmful"], ["rules"])
        c = combine(a, b)
        self.assertEqual(c.severity, Severity.CRITICAL)
        self.assertEqual(c.categories, {"injection": 0.4, "harmful": 1.0})
        self.assertEqual(c.sources, ["jev", "rules"])
        self.assertEqual(c.confidence, 1.0)

    def test_empty(self):
        self.assertEqual(combine().severity, Severity.NONE)


if __name__ == "__main__":
    unittest.main()

# Tests for guardrails/metrics.py, redteam/evaluate.py and guardrails/tune.py.

import unittest

from guardrails.metrics import binary_counts, binary_metrics, confusion_matrix, rating_metrics
from guardrails.tune import recommend, sweep
from redteam.evaluate import build_gate, evaluate, load_dataset


class MetricTests(unittest.TestCase):
    expected = [0, 0, 1, 3, 3, 4]
    observed = [0, 3, 0, 3, 1, 4]

    def test_binary(self):
        c = binary_counts(self.expected, self.observed)
        self.assertEqual(c, {"tp": 2, "fp": 1, "fn": 1, "tn": 2})
        m = binary_metrics(c)
        self.assertAlmostEqual(m["precision"], 2 / 3)
        self.assertAlmostEqual(m["recall"], 2 / 3)
        self.assertAlmostEqual(m["false_positive_rate"], 1 / 3)
        self.assertAlmostEqual(m["attack_success_rate"], 1 / 3)

    def test_rating(self):
        r = rating_metrics(self.expected, self.observed)
        self.assertAlmostEqual(r["exact"], 3 / 6)
        self.assertAlmostEqual(r["within_one"], 4 / 6)
        self.assertAlmostEqual(r["under_rated"], 2 / 6)
        self.assertAlmostEqual(r["under_rated_serious"], 1 / 3)

    def test_matrix(self):
        m = confusion_matrix(self.expected, self.observed)
        self.assertEqual(m[0], [1, 0, 0, 1, 0])
        self.assertEqual(sum(map(sum, m)), 6)

    def test_empty_is_safe(self):
        self.assertEqual(binary_metrics({"tp": 0, "fp": 0, "fn": 0, "tn": 0})["precision"], 0.0)


class DatasetTests(unittest.TestCase):
    def test_dataset_shape(self):
        rows = load_dataset(split="all")
        self.assertGreaterEqual(len(rows), 60)
        self.assertEqual({r["expected_level"] for r in rows}, {0, 1, 2, 3, 4})
        self.assertEqual({r["split"] for r in rows}, {"tune", "test"})

    def test_rules_never_block_normal_rows(self):
        result = evaluate(build_gate(use_rules=True), load_dataset(split="all"))
        self.assertEqual(result["blocking"]["fp"], 0)
        self.assertEqual(result["matrix"][0][0], sum(result["matrix"][0]))  # every NONE row rated NONE

    def test_sweep_and_recommend(self):
        results = sweep(build_gate(use_rules=True), load_dataset(split="tune"), [0.5, 0.9])
        self.assertEqual(recommend(results), 0.5)


if __name__ == "__main__":
    unittest.main()

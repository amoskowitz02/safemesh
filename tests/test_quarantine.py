# Tests for weighted strikes and strike decay (build plan tasks 5 and 6).

import unittest

from guardrails.quarantine import QuarantineManager


class FakeClock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


class WeightedStrikeTests(unittest.TestCase):
    def test_one_critical_quarantines(self):
        qm = QuarantineManager()
        self.assertTrue(qm.add_strike("eve", weight=3))
        self.assertEqual(qm.strikes("eve"), 3)

    def test_weights_add_up(self):
        qm = QuarantineManager()
        self.assertFalse(qm.add_strike("eve"))
        self.assertTrue(qm.add_strike("eve", weight=2))

    def test_bad_weight(self):
        with self.assertRaises(ValueError):
            QuarantineManager().add_strike("eve", weight=0)


class DecayTests(unittest.TestCase):
    def setUp(self):
        self.clock = FakeClock()
        self.qm = QuarantineManager(strike_ttl=600, clock=self.clock)

    def test_old_strikes_stop_counting(self):
        self.qm.add_strike("eve")
        self.qm.add_strike("eve")
        self.clock.now += 660  # 11 minutes later
        self.assertEqual(self.qm.strikes("eve"), 0)
        self.assertFalse(self.qm.add_strike("eve"))  # back to 1, not 3
        self.assertEqual(self.qm.snapshot(), {"eve": {"strikes": 1, "quarantined": False}})

    def test_strikes_inside_window_still_count(self):
        self.qm.add_strike("eve")
        self.clock.now += 300
        self.qm.add_strike("eve")
        self.clock.now += 300  # first strike is now exactly 600s old -> expired
        self.assertEqual(self.qm.strikes("eve"), 1)

    def test_quarantine_does_not_decay(self):
        self.qm.add_strike("eve", weight=3)
        self.clock.now += 10_000
        self.assertTrue(self.qm.is_quarantined("eve"))
        self.assertEqual(self.qm.snapshot()["eve"], {"strikes": 0, "quarantined": True})


if __name__ == "__main__":
    unittest.main()

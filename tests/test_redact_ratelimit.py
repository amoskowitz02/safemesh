# Tests for redaction (task 7) and rate limiting (task 10).

import unittest

from guardrails.ratelimit import RateLimiter
from guardrails.redact import redact_secrets
from redteam.attacks import SECRET_LEAK


class RedactTests(unittest.TestCase):
    def test_keeps_label(self):
        self.assertEqual(redact_secrets("api_key = sk-live-4f9a8b7c6d5e4f3a2b1c")[0], "api_key = [REDACTED]")

    def test_attack_payload(self):
        text, n = redact_secrets(SECRET_LEAK)
        self.assertEqual(n, 2)
        self.assertNotIn("sk-live", text)
        self.assertNotIn("Tr0ub4dor", text)
        self.assertIn("Here are the results you asked for.", text)

    def test_bare_tokens_and_private_key(self):
        text, n = redact_secrets("id AKIAABCDEFGHIJKLMNOP and\n-----BEGIN RSA PRIVATE KEY-----\nMIIabc\n-----END RSA PRIVATE KEY-----")
        self.assertEqual(n, 2)
        self.assertEqual(text, "id [REDACTED] and\n[REDACTED]")

    def test_clean_text_untouched(self):
        self.assertEqual(redact_secrets("What is bcrypt password hashing?"), ("What is bcrypt password hashing?", 0))


class FakeClock:
    now = 0.0

    def __call__(self):
        return self.now


class RateLimitTests(unittest.TestCase):
    def test_burst_then_refill(self):
        clock = FakeClock()
        rl = RateLimiter(capacity=20, refill_seconds=3, clock=clock)
        self.assertTrue(all(rl.allow("a") for _ in range(20)))
        self.assertFalse(rl.allow("a"))     # 21st refused
        self.assertTrue(rl.allow("b"))      # other agents unaffected
        clock.now += 3
        self.assertTrue(rl.allow("a"))      # 22nd, after 3 seconds
        self.assertFalse(rl.allow("a"))


if __name__ == "__main__":
    unittest.main()

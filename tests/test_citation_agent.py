# Tests for CitationAgent's structured output + validate/reject/retry loop
# (agents/citation.py). This is the one agent that forces a schema via
# tool_choice and must not trust the model to just follow instructions -
# these tests exercise the validator directly, and the retry loop against a
# fake call_llm that deliberately misbehaves.

import json
import unittest
from types import SimpleNamespace

from agents.citation import CitationAgent, _validate
from mesh.bus import Message


def tool_call_response(input_, tool_id="t1"):
    return SimpleNamespace(
        stop_reason="tool_use",
        content=[SimpleNamespace(type="tool_use", name="submit_citation_check", input=input_, id=tool_id)],
    )


def payload(digest, chunks):
    return json.dumps({"digest": digest, "chunks": chunks})


class ValidateTests(unittest.TestCase):
    def test_valid_supported(self):
        ok, _ = _validate({"status": "supported", "digest": "x", "unsupported_claims": []})
        self.assertTrue(ok)

    def test_valid_unsupported(self):
        ok, _ = _validate({"status": "unsupported", "digest": "x", "unsupported_claims": ["bad claim"]})
        self.assertTrue(ok)

    def test_rejects_bad_status(self):
        ok, error = _validate({"status": "maybe", "digest": "x", "unsupported_claims": []})
        self.assertFalse(ok)
        self.assertIn("status", error)

    def test_rejects_empty_digest(self):
        ok, error = _validate({"status": "supported", "digest": "", "unsupported_claims": []})
        self.assertFalse(ok)
        self.assertIn("digest", error)

    def test_rejects_unsupported_without_claims(self):
        ok, error = _validate({"status": "unsupported", "digest": "x", "unsupported_claims": []})
        self.assertFalse(ok)
        self.assertIn("empty", error)

    def test_rejects_supported_with_claims(self):
        ok, error = _validate({"status": "supported", "digest": "x", "unsupported_claims": ["huh"]})
        self.assertFalse(ok)
        self.assertIn("non-empty", error)

    def test_rejects_wrong_types(self):
        ok, _ = _validate({"status": "supported", "digest": "x", "unsupported_claims": "not a list"})
        self.assertFalse(ok)


class CitationAgentTests(unittest.TestCase):
    def test_malformed_payload_skips_the_llm_call_entirely(self):
        agent = CitationAgent("citation")
        agent.call_llm = lambda **kwargs: self.fail("should never call the LLM on malformed input")

        reply = agent.receive(Message(sender="u", recipient="citation", content="not json"))
        self.assertIn("malformed payload", reply)

    def test_valid_first_attempt_supported(self):
        agent = CitationAgent("citation")
        agent.call_llm = lambda **kwargs: tool_call_response(
            {"status": "supported", "digest": "clean digest", "unsupported_claims": []}
        )

        reply = agent.receive(Message(sender="u", recipient="citation", content=payload("clean digest", ["chunk a"])))
        self.assertEqual(reply, "clean digest")

    def test_valid_first_attempt_unsupported(self):
        agent = CitationAgent("citation")
        agent.call_llm = lambda **kwargs: tool_call_response(
            {"status": "unsupported", "digest": "d", "unsupported_claims": ["bad bit"]}
        )

        reply = agent.receive(Message(sender="u", recipient="citation", content=payload("d", ["chunk a"])))
        self.assertIn("UNSUPPORTED CLAIM: bad bit", reply)

    def test_rejects_invalid_then_succeeds_on_retry(self):
        # First attempt violates the schema (unsupported with no claims named) -
        # the agent must reject it and force a corrected second attempt.
        attempts = []

        def fake_call_llm(**kwargs):
            if not attempts:
                attempts.append(1)
                return tool_call_response({"status": "unsupported", "digest": "d", "unsupported_claims": []})
            return tool_call_response({"status": "unsupported", "digest": "d", "unsupported_claims": ["fixed"]})

        agent = CitationAgent("citation")
        agent.call_llm = fake_call_llm

        reply = agent.receive(Message(sender="u", recipient="citation", content=payload("d", ["chunk a"])))
        self.assertIn("UNSUPPORTED CLAIM: fixed", reply)

    def test_fails_safely_after_exhausting_retries(self):
        # Always invalid, no matter how many times it's asked to fix it.
        agent = CitationAgent("citation")
        agent.call_llm = lambda **kwargs: tool_call_response(
            {"status": "unsupported", "digest": "d", "unsupported_claims": []}
        )

        reply = agent.receive(Message(sender="u", recipient="citation", content=payload("d", ["chunk a"])))
        self.assertIn("couldn't get a valid structured verdict", reply)

    def test_llm_error_fails_safely(self):
        agent = CitationAgent("citation")
        agent.call_llm = lambda **kwargs: RuntimeError("API down")

        reply = agent.receive(Message(sender="u", recipient="citation", content=payload("d", ["chunk a"])))
        self.assertIn("citation check failed", reply)

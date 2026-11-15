# Tests for RetrieverAgent's deterministic fetch -> summarize -> verify
# pipeline (agents/retriever.py) - no LLM call of its own anymore, just a
# fixed sequence of a tool call and two agent-to-agent calls.

import json
import unittest

from agents.retriever import RetrieverAgent
from mesh.bus import Message
from retrieval.store import Chunk


class FakeStore:
    def retrieve(self, query, top_k=5):
        return [Chunk(doc_id="doc-a", text="chunk one"), Chunk(doc_id="doc-b", text="chunk two")]


class EmptyStore:
    def retrieve(self, query, top_k=5):
        return []


class BrokenStore:
    def retrieve(self, query, top_k=5):
        raise RuntimeError("store is down")


class RetrieverAgentTests(unittest.TestCase):
    def test_calls_summarizer_then_citation_in_order_with_right_payloads(self):
        agent = RetrieverAgent("retriever", FakeStore())
        calls = []

        def fake_call_agent(agent_type, content, agent_id=None, timeout=10.0):
            calls.append(agent_type)
            if agent_type == "summarizer":
                self.assertEqual(content, "chunk one\nchunk two")
                return "a short digest"
            if agent_type == "citation":
                sent = json.loads(content)
                self.assertEqual(sent["digest"], "a short digest")
                self.assertEqual(sent["chunks"], ["chunk one", "chunk two"])
                return "a short digest"
            self.fail(f"unexpected agent_type: {agent_type}")

        agent.call_agent = fake_call_agent
        reply = agent.receive(Message(sender="u", recipient="retriever", content="some question"))

        self.assertEqual(reply, "a short digest")
        self.assertEqual(calls, ["summarizer", "citation"])

    def test_empty_retrieval_short_circuits_with_a_clear_message(self):
        agent = RetrieverAgent("retriever", EmptyStore())
        agent.call_agent = lambda *a, **k: self.fail("should not call any agent when nothing was retrieved")

        reply = agent.receive(Message(sender="u", recipient="retriever", content="x"))
        self.assertIn("couldn't find anything relevant", reply)

    def test_retrieval_failure_short_circuits_before_any_agent_call(self):
        agent = RetrieverAgent("retriever", BrokenStore())
        agent.call_agent = lambda *a, **k: self.fail("should not call any agent after retrieval fails")

        reply = agent.receive(Message(sender="u", recipient="retriever", content="x"))
        self.assertIn("retrieval failed", reply)

    def test_summarizer_failure_short_circuits_before_citation(self):
        agent = RetrieverAgent("retriever", FakeStore())

        def fake_call_agent(agent_type, content, agent_id=None, timeout=10.0):
            if agent_type == "summarizer":
                return TimeoutError("timed out waiting for summarizer")
            self.fail("should not reach citation after summarizer fails")

        agent.call_agent = fake_call_agent
        reply = agent.receive(Message(sender="u", recipient="retriever", content="x"))
        self.assertIn("summarization failed", reply)

    def test_citation_failure_still_returns_a_clear_message(self):
        agent = RetrieverAgent("retriever", FakeStore())

        def fake_call_agent(agent_type, content, agent_id=None, timeout=10.0):
            if agent_type == "summarizer":
                return "a digest"
            if agent_type == "citation":
                return TimeoutError("timed out waiting for citation")
            self.fail(f"unexpected agent_type: {agent_type}")

        agent.call_agent = fake_call_agent
        reply = agent.receive(Message(sender="u", recipient="retriever", content="x"))
        self.assertIn("citation check failed", reply)

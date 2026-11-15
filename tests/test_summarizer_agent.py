# Tests for SummarizerAgent (agents/summarizer.py) - no tools, one direct LLM call.

import unittest
from types import SimpleNamespace

from agents.summarizer import SummarizerAgent
from mesh.bus import Message


class SummarizerAgentTests(unittest.TestCase):
    def test_returns_direct_text(self):
        agent = SummarizerAgent("summarizer")
        agent.call_llm = lambda **kwargs: SimpleNamespace(
            stop_reason="end_turn",
            content=[SimpleNamespace(type="text", text="Condensed digest.")],
        )

        reply = agent.receive(Message(sender="u", recipient="summarizer", content="raw chunk text"))
        self.assertEqual(reply, "Condensed digest.")

    def test_passes_no_tools(self):
        captured = {}

        def fake_call_llm(**kwargs):
            captured.update(kwargs)
            return SimpleNamespace(stop_reason="end_turn", content=[SimpleNamespace(type="text", text="ok")])

        agent = SummarizerAgent("summarizer")
        agent.call_llm = fake_call_llm
        agent.receive(Message(sender="u", recipient="summarizer", content="x"))

        self.assertEqual(captured.get("tools"), [])

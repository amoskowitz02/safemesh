# Tests for OrchestratorAgent routing between Flow A (ask_retriever) and
# Flow B (ask_status) - agents/demo.py. Also a regression check that
# run_system_check stays removed now that StatusAgent replaces it.

import unittest
from types import SimpleNamespace

from agents.demo import OrchestratorAgent
from mesh.bus import Message


def tool_response(name, input_, tool_id="t1"):
    return SimpleNamespace(
        stop_reason="tool_use",
        content=[SimpleNamespace(type="tool_use", name=name, input=input_, id=tool_id)],
    )


def text_response(text):
    return SimpleNamespace(stop_reason="end_turn", content=[SimpleNamespace(type="text", text=text)])


class OrchestratorRoutingTests(unittest.TestCase):
    def test_content_question_routes_to_retriever(self):
        agent = OrchestratorAgent("orchestrator")
        calls = []

        def fake_call_agent(agent_type, content, agent_id=None, timeout=10.0):
            calls.append(agent_type)
            return "an answer from the knowledge base"

        agent.call_agent = fake_call_agent
        responses = iter([
            tool_response("ask_retriever", {"question": "what is our remote work policy?"}),
            text_response("Final answer."),
        ])
        agent.call_llm = lambda **kwargs: next(responses)

        reply = agent.receive(Message(sender="u", recipient="orchestrator", content="What is our remote work policy?"))
        self.assertEqual(calls, ["retriever"])
        self.assertEqual(reply, "Final answer.")

    def test_status_question_routes_to_status(self):
        agent = OrchestratorAgent("orchestrator")
        calls = []

        def fake_call_agent(agent_type, content, agent_id=None, timeout=10.0):
            calls.append(agent_type)
            return "queued"

        agent.call_agent = fake_call_agent
        responses = iter([
            tool_response("ask_status", {"question": "what's the status of job-1?"}),
            text_response("It's queued."),
        ])
        agent.call_llm = lambda **kwargs: next(responses)

        reply = agent.receive(Message(sender="u", recipient="orchestrator", content="What's the status of job-1?"))
        self.assertEqual(calls, ["status"])
        self.assertEqual(reply, "It's queued.")

    def test_tool_set_is_exactly_ask_retriever_and_ask_status(self):
        # Regression check: run_system_check should not come back.
        agent = OrchestratorAgent("orchestrator")
        captured = {}

        def fake_call_llm(**kwargs):
            captured["tools"] = kwargs.get("tools")
            return text_response("ok")

        agent.call_llm = fake_call_llm
        agent.receive(Message(sender="u", recipient="orchestrator", content="hi"))

        tool_names = {t["name"] for t in captured["tools"]}
        self.assertEqual(tool_names, {"ask_retriever", "ask_status"})

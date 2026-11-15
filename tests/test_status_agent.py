# Tests for FakeJobTracker and StatusAgent's tool selection (agents/demo.py, agents/status.py).

import unittest
from types import SimpleNamespace

from agents.demo import FakeJobTracker
from agents.status import StatusAgent
from mesh.bus import Message


def tool_response(name, input_, tool_id="t1"):
    return SimpleNamespace(
        stop_reason="tool_use",
        content=[SimpleNamespace(type="tool_use", name=name, input=input_, id=tool_id)],
    )


def text_response(text):
    return SimpleNamespace(stop_reason="end_turn", content=[SimpleNamespace(type="text", text=text)])


class FakeJobTrackerTests(unittest.TestCase):
    def setUp(self):
        self.tracker = FakeJobTracker()

    def test_known_job_ids(self):
        self.assertEqual(self.tracker.lookup("job-104"), "complete")
        self.assertEqual(self.tracker.lookup("job-311"), "queued")

    def test_unknown_job_id(self):
        self.assertEqual(self.tracker.lookup("job-999"), "no job found with that id")


class StatusAgentTests(unittest.TestCase):
    def setUp(self):
        self.agent = StatusAgent("status", FakeJobTracker())
        self.agent.mesh = SimpleNamespace(snapshot=lambda: {"by_type": {}, "leases": []})

    def test_job_status_question_calls_check_job_status(self):
        responses = iter([
            tool_response("check_job_status", {"job_id": "job-104"}),
            text_response("Job-104 is complete."),
        ])
        self.agent.call_llm = lambda **kwargs: next(responses)

        reply = self.agent.receive(Message(sender="u", recipient="status", content="What's the status of job-104?"))
        self.assertEqual(reply, "Job-104 is complete.")

    def test_mesh_status_question_calls_check_mesh_status(self):
        self.agent.mesh = SimpleNamespace(
            snapshot=lambda: {"by_type": {"retriever": {"active": 1, "cap": 3}}, "leases": []}
        )
        responses = iter([
            tool_response("check_mesh_status", {}),
            text_response("1 retriever is active."),
        ])
        self.agent.call_llm = lambda **kwargs: next(responses)

        reply = self.agent.receive(Message(sender="u", recipient="status", content="How many agents are active?"))
        self.assertEqual(reply, "1 retriever is active.")

    def test_unknown_job_id_surfaces_the_not_found_message(self):
        responses = iter([
            tool_response("check_job_status", {"job_id": "job-999"}),
            text_response("I couldn't find job-999."),
        ])
        second_call_messages = []

        def fake_call_llm(**kwargs):
            second_call_messages.append(kwargs["messages"])
            return next(responses)

        self.agent.call_llm = fake_call_llm
        self.agent.receive(Message(sender="u", recipient="status", content="What's the status of job-999?"))

        # The second call_llm invocation includes the tool_result fed back
        # from the first - that's where the actual lookup result lands.
        tool_result_content = second_call_messages[1][-1]["content"][0]["content"]
        self.assertEqual(tool_result_content, "no job found with that id")

# Tests for the Agent base class (agents/base.py) - dispatch loop, deliver()
# vs inbox routing, call_tool, call_llm's error handling, run_agentic_loop,
# and call_agent's lease/reply-matching mechanics. No real API calls - every
# LLM call is faked via a monkeypatched call_llm/anthropic module, matching
# this repo's existing no-mocking-library test style.

import queue
import time
import unittest
from types import SimpleNamespace

import agents.base as base_module
from agents.base import Agent
from mesh.bus import Message


class EchoAgent(Agent):
    """Minimal concrete Agent for testing - echoes its input back."""

    def receive(self, message):
        return f"echo:{message.content}"


class SilentAgent(Agent):
    """Minimal concrete Agent that never replies (receive returns None)."""

    def receive(self, message):
        return None


def tool_response(name, input_, tool_id="t1"):
    return SimpleNamespace(
        stop_reason="tool_use",
        content=[SimpleNamespace(type="tool_use", name=name, input=input_, id=tool_id)],
    )


def text_response(text):
    return SimpleNamespace(stop_reason="end_turn", content=[SimpleNamespace(type="text", text=text)])


class AbstractEnforcementTests(unittest.TestCase):
    def test_cannot_instantiate_agent_directly(self):
        with self.assertRaises(TypeError):
            Agent("x")


class DeliverTests(unittest.TestCase):
    def test_non_reply_message_goes_to_inbox(self):
        agent = EchoAgent("x")
        msg = Message(sender="u", recipient="x", content="hi")
        agent.deliver(msg)
        self.assertIs(agent.inbox.get_nowait(), msg)

    def test_matched_reply_goes_to_pending_waiter_not_inbox(self):
        agent = EchoAgent("x")
        reply_q = queue.Queue()
        agent._pending["corr-1"] = reply_q
        msg = Message(sender="other", recipient="x", content="result", correlation_id="corr-1", is_reply=True)

        agent.deliver(msg)

        self.assertIs(reply_q.get_nowait(), msg)
        self.assertTrue(agent.inbox.empty())

    def test_stale_reply_is_dropped_silently(self):
        agent = EchoAgent("x")
        msg = Message(sender="other", recipient="x", content="late", correlation_id="corr-gone", is_reply=True)

        agent.deliver(msg)  # should not raise

        self.assertTrue(agent.inbox.empty())


class DispatchLoopTests(unittest.TestCase):
    def test_receive_result_is_routed_as_a_reply(self):
        agent = EchoAgent("x")
        agent.agent_id = "lease-1"
        routed = []
        on_work_done_calls = []
        agent.mesh = SimpleNamespace(
            route=lambda m: routed.append(m),
            on_work_done=lambda agent_id, ctx: on_work_done_calls.append((agent_id, ctx)),
        )
        agent.start()
        try:
            agent.deliver(Message(sender="caller", recipient="x", content="ping", correlation_id="c1"))
            deadline = time.time() + 2
            while not routed and time.time() < deadline:
                time.sleep(0.01)
        finally:
            agent.stop()

        self.assertEqual(len(routed), 1)
        reply = routed[0]
        self.assertEqual(reply.sender, "lease-1")
        self.assertEqual(reply.recipient, "caller")
        self.assertEqual(reply.content, "echo:ping")
        self.assertEqual(reply.correlation_id, "c1")
        self.assertTrue(reply.is_reply)
        self.assertEqual(on_work_done_calls, [("lease-1", {})])

    def test_none_result_sends_no_reply(self):
        agent = SilentAgent("x")
        agent.agent_id = "lease-1"
        routed = []
        agent.mesh = SimpleNamespace(route=lambda m: routed.append(m), on_work_done=lambda *a: None)
        agent.start()
        try:
            agent.deliver(Message(sender="caller", recipient="x", content="ping"))
            time.sleep(0.1)
        finally:
            agent.stop()

        self.assertEqual(routed, [])

    def test_stop_cleanly_joins_the_thread(self):
        agent = EchoAgent("x")
        agent.start()
        agent.stop()
        self.assertFalse(agent._thread.is_alive())


class HeartbeatTests(unittest.TestCase):
    def test_is_alive_true_right_after_touch(self):
        agent = EchoAgent("x")
        agent.touch_heartbeat()
        self.assertTrue(agent.is_alive(timeout=5))

    def test_is_alive_false_once_stale(self):
        agent = EchoAgent("x")
        agent._last_heartbeat = time.time() - 100
        self.assertFalse(agent.is_alive(timeout=5))


class CallToolTests(unittest.TestCase):
    def test_returns_the_function_result(self):
        agent = EchoAgent("x")
        result = agent.call_tool(lambda a, b: a + b, 2, 3)
        self.assertEqual(result, 5)

    def test_returns_the_exception_instead_of_raising(self):
        agent = EchoAgent("x")

        def boom():
            raise ValueError("nope")

        result = agent.call_tool(boom)
        self.assertIsInstance(result, ValueError)


class CallLlmTests(unittest.TestCase):
    def test_catches_exceptions_from_the_sdk_instead_of_raising(self):
        original_anthropic = base_module.anthropic

        class BrokenAnthropicModule:
            @staticmethod
            def Anthropic():
                raise RuntimeError("no API key configured")

        base_module.anthropic = BrokenAnthropicModule()
        try:
            agent = EchoAgent("x")
            result = agent.call_llm(messages=[{"role": "user", "content": "hi"}])
        finally:
            base_module.anthropic = original_anthropic

        self.assertIsInstance(result, RuntimeError)


class RunAgenticLoopTests(unittest.TestCase):
    def test_text_only_response_returns_joined_text(self):
        agent = EchoAgent("x")
        agent.call_llm = lambda **kwargs: text_response("final answer")
        result = agent.run_agentic_loop("sys", "question", tool_specs={})
        self.assertEqual(result, "final answer")

    def test_tool_use_then_text_calls_the_right_tool(self):
        agent = EchoAgent("x")
        calls = []

        def my_tool(x):
            calls.append(x)
            return x * 2

        responses = iter([tool_response("double", {"x": 21}), text_response("done, got 42")])
        agent.call_llm = lambda **kwargs: next(responses)

        tool_specs = {"double": {"description": "doubles x", "input_schema": {}, "fn": my_tool}}
        result = agent.run_agentic_loop("sys", "question", tool_specs)

        self.assertEqual(calls, [21])
        self.assertEqual(result, "done, got 42")

    def test_unknown_tool_name_does_not_crash(self):
        agent = EchoAgent("x")
        responses = iter([tool_response("not_a_real_tool", {}), text_response("recovered")])
        agent.call_llm = lambda **kwargs: next(responses)

        result = agent.run_agentic_loop("sys", "question", tool_specs={})
        self.assertEqual(result, "recovered")

    def test_llm_error_returns_a_safe_message(self):
        agent = EchoAgent("x")
        agent.call_llm = lambda **kwargs: RuntimeError("API down")
        result = agent.run_agentic_loop("sys", "question", tool_specs={})
        self.assertIn("ran into a problem", result)

    def test_exhausting_max_iterations_returns_a_safe_message(self):
        agent = EchoAgent("x")
        agent.call_llm = lambda **kwargs: tool_response("loop_forever", {})
        tool_specs = {"loop_forever": {"description": "d", "input_schema": {}, "fn": lambda: "again"}}

        result = agent.run_agentic_loop("sys", "question", tool_specs, max_iterations=3)
        self.assertIn("step limit", result)


class CallAgentTests(unittest.TestCase):
    def test_raises_if_called_without_a_lease(self):
        agent = EchoAgent("x")  # agent_id is None - never leased
        with self.assertRaises(RuntimeError):
            agent.call_agent("retriever", "question")

    def test_happy_path_returns_reply_content_and_cleans_up_pending(self):
        agent = EchoAgent("x")
        agent.agent_id = "lease-1"
        routed = []

        def fake_route(message):
            routed.append(message)
            # Simulate the callee replying immediately, the way deliver()
            # would hand a matched reply straight to the pending waiter.
            reply_q = agent._pending[message.correlation_id]
            reply_q.put(Message(
                sender="child-lease", recipient="lease-1", content="child says hi",
                correlation_id=message.correlation_id, is_reply=True,
            ))

        agent.mesh = SimpleNamespace(
            request_lease=lambda agent_type, owner, agent_id=None: "child-lease",
            route=fake_route,
        )

        result = agent.call_agent("retriever", "a question")

        self.assertEqual(result, "child says hi")
        self.assertEqual(len(routed), 1)
        self.assertEqual(routed[0].sender, "lease-1")
        self.assertEqual(routed[0].recipient, "child-lease")
        self.assertEqual(agent._pending, {})  # cleaned up in the finally block

    def test_timeout_returns_a_timeout_error_without_raising(self):
        agent = EchoAgent("x")
        agent.agent_id = "lease-1"
        agent.mesh = SimpleNamespace(
            request_lease=lambda agent_type, owner, agent_id=None: "child-lease",
            route=lambda message: None,  # never replies
        )

        result = agent.call_agent("retriever", "a question", timeout=0.05)

        self.assertIsInstance(result, TimeoutError)
        self.assertEqual(agent._pending, {})

    def test_lease_timeout_returns_a_timeout_error_without_raising(self):
        # Issue #18 - request_lease() itself can time out (type at its
        # instance cap with no slot freeing up), distinct from the reply-
        # wait timeout above. Should fail the same safe way: return the
        # exception instead of raising, and never register a pending waiter
        # for a lease that was never actually granted.
        agent = EchoAgent("x")
        agent.agent_id = "lease-1"

        def never_grants_a_lease(agent_type, owner, agent_id=None):
            raise TimeoutError(f"no {agent_type} slot available within 60s")

        agent.mesh = SimpleNamespace(request_lease=never_grants_a_lease, route=lambda message: None)

        result = agent.call_agent("retriever", "a question")

        self.assertIsInstance(result, TimeoutError)
        self.assertEqual(agent._pending, {})


class ContextStubTests(unittest.TestCase):
    def test_base_snapshot_context_is_empty(self):
        agent = EchoAgent("x")
        self.assertEqual(agent.snapshot_context(), {})

    def test_base_restore_context_is_a_no_op(self):
        agent = EchoAgent("x")
        self.assertIsNone(agent.restore_context({"anything": 1}))

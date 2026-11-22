# Lane: Mesh + Agents + RAG (Adam)
# Base class every agent type inherits from.

import queue
import threading
import time
from abc import ABC, abstractmethod

import anthropic

from mesh.bus import Message

LLM_MODEL = "claude-haiku-5-5"  # each agent's "brain" - fast/cheap, fits a small model


class Agent(ABC):
    """Every agent in the mesh is one of these. Subclass it for each agent type."""

    def __init__(self, name: str):
        self.name = name

        self.inbox = queue.Queue()
        self.mesh = None
        self.agent_id = None  # set by the coordinator when it spawns this instance for a lease

        self._last_heartbeat = time.time()
        self._pending: dict[str, queue.Queue] = {}
        self._lock = threading.Lock()
        self._thread = None
        self._running = False

    def attach_mesh(self, mesh):
        """Give this agent a reference to the mesh/coordinator it can call out through."""
        self.mesh = mesh

    def start(self):
        """Start this agent's own thread, which runs its dispatch loop (added next, in _run)."""
        self._running = True
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def stop(self):
        """Stop this agent's thread (used when the coordinator cold-stores this instance)."""
        self._running = False
        self.inbox.put(None)  # sentinel to unblock the loop's blocking get()
        if self._thread is not None:
            self._thread.join(timeout=2)

    def _run(self):
        """
        Dispatch loop, one message at a time: every message that reaches
        this loop is new work (a reply this instance is waiting on is
        matched and delivered straight to its waiter inside deliver(),
        never through here - see deliver()'s own docstring for why that
        matters), handed to receive(), with the result (if any) sent back
        as a reply through the mesh.
        """
        while self._running:
            msg = self.inbox.get()
            self.touch_heartbeat()

            if msg is None:  # stop()'s sentinel
                break

            self._log(f"got a request from {msg.sender}: {msg.content!r}")
            result = self.receive(msg)

            if result is not None and self.mesh is not None:
                reply = Message(
                    # self.agent_id when leased (unique per instance,
                    # consistent with call_agent()'s request-side identity);
                    # falls back to self.name for a non-leased agent (none
                    # exist today, but defensive). Not used for routing
                    # (replies route by correlation_id in deliver()), just
                    # for correct/consistent log output and symmetry.
                    sender=self.agent_id if self.agent_id is not None else self.name,
                    recipient=msg.sender,
                    content=result,
                    correlation_id=msg.correlation_id,
                    is_reply=True,
                )
                self.mesh.route(reply)
                self._log(f"responded to {msg.sender}")

                if self.agent_id is not None:
                    self.mesh.on_work_done(self.agent_id, self.snapshot_context())

    def deliver(self, message):
        """
        Thread-safe entry point the bus/coordinator use to hand this
        instance mail, called from WHATEVER thread is sending (often
        another agent's own dispatch thread, not this instance's).

        A reply to a genuine call_agent() interaction (always tagged with a
        real, non-None correlation_id - see call_agent()) is matched and
        delivered straight to that waiter here, not through inbox/_run().
        This matters: if agent A's receive() calls call_agent() on agent B,
        A's own _run() thread blocks inside that call - it can't also be
        the thing that later picks B's reply out of its own inbox and hands
        it off, since that would mean the thread is waiting on itself.
        Matching here, in the delivering thread, sidesteps that entirely.

        A message with no correlation_id (e.g. a plain top-level request/
        reply exchange with something outside the lease system, like the
        two-terminal demo's ClientBridgeAgent) was never routed through
        call_agent() and has no _pending entry to match - it always goes
        to inbox instead, for whatever's consuming it directly (receive()
        via _run(), or external code blocking on .inbox.get() itself).
        """
        if message.is_reply and message.correlation_id is not None:
            with self._lock:
                reply_q = self._pending.get(message.correlation_id)
            if reply_q is not None:
                reply_q.put(message)
            else:
                # A reply to a correlation_id we're no longer waiting on -
                # the call_agent() that sent the original request already
                # timed out and cleaned up. Drop it; it's not new work.
                self._log(f"dropped a stale/late reply from {message.sender} (already timed out)")
            return

        self.inbox.put(message)

    def touch_heartbeat(self):
        """Record that this instance is actively doing something right now."""
        self._last_heartbeat = time.time()

    def _log(self, event: str):
        """Print a one-line event for the live mesh log (used by the demo's terminal dashboard)."""
        print(f"[{self.name}] {event}")

    def is_alive(self, timeout: float) -> bool:
        """Whether this instance has touched its heartbeat within the last `timeout` seconds."""
        return time.time() - self._last_heartbeat < timeout

    def call_tool(self, fn, *args, **kwargs):
        """
        Call a plain synchronous function as a tool, touching the heartbeat
        before and after so a long-running tool call doesn't look stalled.
        Returns the function's result, or the exception itself if it raised
        (so a bad tool call shows up in the reply instead of crashing the
        agent's dispatch loop).
        """
        self.touch_heartbeat()
        self._log(f"calling tool {getattr(fn, '__name__', fn)}")
        try:
            result = fn(*args, **kwargs)
        except Exception as e:
            result = e
        self.touch_heartbeat()
        return result

    def call_llm(self, messages, system=None, tools=None, tool_choice=None, max_tokens=1024):
        """
        One raw call to this agent's LLM "brain". Returns the API response
        (an anthropic Message), or the exception itself if the call failed
        - same pattern as call_tool, so e.g. a missing API key shows up here
        instead of crashing the agent.

        tool_choice forces a specific tool instead of letting the model
        decide - e.g. {"type": "tool", "name": "submit_x"} - for agents that
        need a guaranteed structured response rather than optional tool use
        (see CitationAgent's validate-and-retry loop).
        """
        self.touch_heartbeat()
        try:
            client = anthropic.Anthropic()  # reads ANTHROPIC_API_KEY from the environment
            kwargs = {"model": LLM_MODEL, "max_tokens": max_tokens, "messages": messages}
            if system is not None:
                kwargs["system"] = system
            if tools is not None:
                kwargs["tools"] = tools
            if tool_choice is not None:
                kwargs["tool_choice"] = tool_choice
            result = client.messages.create(**kwargs)
        except Exception as e:
            result = e
        self.touch_heartbeat()
        return result

    def run_agentic_loop(self, system_prompt: str, user_content: str, tool_specs: dict, max_iterations: int = 5) -> str:
        """
        This agent's actual decision-making: ask the LLM what to do, and if
        it requests a tool, run it (via call_tool) and feed the result back,
        repeating until the LLM returns a final text reply instead of
        another tool call - or max_iterations is hit, a safety cap, not an
        expected outcome.

        tool_specs: {tool_name: {"description": str, "input_schema": dict, "fn": callable}}
        """
        tools_param = [
            {"name": name, "description": spec["description"], "input_schema": spec["input_schema"]}
            for name, spec in tool_specs.items()
        ]

        messages = [{"role": "user", "content": user_content}]

        for _ in range(max_iterations):
            response = self.call_llm(messages=messages, system=system_prompt, tools=tools_param)

            if isinstance(response, Exception):
                return f"Sorry, I ran into a problem thinking about that: {response}"

            if response.stop_reason != "tool_use":
                text_blocks = [block.text for block in response.content if block.type == "text"]
                return "".join(text_blocks) if text_blocks else "(no response)"

            messages.append({"role": "assistant", "content": response.content})

            tool_results = []
            for block in response.content:
                if block.type != "tool_use":
                    continue
                spec = tool_specs.get(block.name)
                if spec is None:
                    tool_output = f"Unknown tool: {block.name}"
                else:
                    tool_output = self.call_tool(spec["fn"], **block.input)
                tool_results.append({
                    "type": "tool_result",
                    "tool_use_id": block.id,
                    "content": str(tool_output),
                })

            messages.append({"role": "user", "content": tool_results})

        return "I wasn't able to finish that within my step limit."

    def call_agent(self, agent_type: str, content, agent_id: str | None = None, timeout: float = 10.0):
        """
        Call an agent of the given type and block until it replies, or
        until `timeout` seconds pass. Pass back a previously-returned
        agent_id to keep talking to that same leased identity (a follow-up
        on the same task) instead of requesting a fresh one.
        """
        if self.agent_id is None:
            # self.name is shared by every instance of a type (e.g. every
            # RetrieverAgent is named "retriever") - using it as an owner/
            # sender identity would make leases indistinguishable between
            # concurrent instances of the same type. self.agent_id is
            # unique per instance (set by the coordinator when it spawns/
            # reloads this instance for a lease) and is what the lease
            # table is actually keyed on. This path is unreachable today
            # (every agent type that can call this is always leased first),
            # but a future agent type could get here - fail loud rather
            # than silently passing owner=None through.
            raise RuntimeError(
                f"{self.name} called call_agent() without its own lease "
                "(self.agent_id is None) - call_agent() is only valid "
                "inside a leased instance's receive()."
            )

        self._log(f"asking a {agent_type} agent for help")
        try:
            correlation_id = self.mesh.request_lease(agent_type, owner=self.agent_id, agent_id=agent_id)
        except TimeoutError as e:
            # No slot ever freed up (issue #18 - e.g. a loop of agents
            # recursively leasing each other until a type's cap is
            # exhausted). Same "return the exception, don't raise" pattern
            # as the reply-wait timeout below, so callers don't need to
            # special-case this failure mode.
            self._log(f"couldn't get a {agent_type} lease: {e}")
            return e

        reply_q = queue.Queue()
        with self._lock:
            self._pending[correlation_id] = reply_q

        self.mesh.route(Message(
            sender=self.agent_id,
            recipient=correlation_id,
            content=content,
            correlation_id=correlation_id,
        ))

        self._log(f"waiting on {agent_type} ({correlation_id}), going idle")
        try:
            reply = reply_q.get(timeout=timeout)
            self._log(f"{agent_type} ({correlation_id}) replied, resuming")
            return reply.content
        except queue.Empty:
            self._log(f"{agent_type} ({correlation_id}) timed out after {timeout}s, resuming anyway")
            return TimeoutError(f"{agent_type} ({correlation_id}) did not respond within {timeout}s")
        finally:
            with self._lock:
                self._pending.pop(correlation_id, None)

    def snapshot_context(self) -> dict:
        """
        What this instance needs to pick back up where it left off, so the
        coordinator can serialize it to cold storage and restore it into a
        fresh instance later. Base implementation: no state to carry over.
        Override in a subclass that actually accumulates state across turns.
        """
        return {}

    def restore_context(self, context: dict):
        """Load previously-snapshotted state back into a freshly-booted instance."""
        pass

    @abstractmethod
    def receive(self, message):
        """Handle an incoming message. Subclasses implement their own logic here."""
        raise NotImplementedError

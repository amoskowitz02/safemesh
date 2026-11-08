# Lane: Mesh + Agents + RAG (Adam)
# Message passing between agents. Other lanes import from here, don't edit it.

from dataclasses import dataclass, field
from datetime import datetime


@dataclass
class Message:
    """One message sent from one agent to another."""
    sender: str
    recipient: str
    content: str
    timestamp: datetime = field(default_factory=datetime.now)
    correlation_id: str | None = None
    # correlation_id is overloaded: it addresses a specific leased instance
    # AND tags a message for reply-matching. is_reply disambiguates the two
    # - a request carries a correlation_id but is_reply=False; only an
    # actual reply sets it True, which is what a receiving agent's dispatch
    # loop uses to tell "new work addressed to my lease" apart from "a
    # reply I'm waiting on" (or no longer waiting on - see agents/base.py).
    is_reply: bool = False
    # TODO: add a taint label field once guardrails needs to mark untrusted content


class MeshBus:
    """Routes messages between registered agents."""

    def __init__(self, coordinator=None, gate=None):
        self._agents = {}  # agent name -> Agent instance
        self._coordinator = coordinator
        self.gate = gate  # optional; None bypasses the Gate check entirely

    def register(self, agent):
        """Register a directly-addressed agent (looked up by name), as opposed to a leased identity."""
        self._agents[agent.name] = agent

    def send(self, message: Message):
        """
        Gate-check the message (if a Gate is attached - bypassed when None,
        so this never depends on the guardrails lane's still-stubbed
        Gate.check()), then hand off to the coordinator if one's attached,
        or deliver straight to a registered agent as the simplest fallback.
        """
        if self.gate is not None and not self.gate.check(message):
            return False

        if self._coordinator is not None:
            self._coordinator.route(message)
        else:
            self._agents[message.recipient].deliver(message)

        return True

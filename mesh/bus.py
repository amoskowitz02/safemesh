# Lane: Mesh + Agents + RAG (Adam)
# Message passing between agents. Other lanes import from here.
# (send() calls the Gate - wired in by the Security lane for issues #5 and #14.)

from dataclasses import dataclass, field
from datetime import datetime


@dataclass
class Message:
    """One message sent from one agent to another."""
    sender: str
    recipient: str
    content: str
    timestamp: datetime = field(default_factory=datetime.now)
    # TODO: add a taint label field once guardrails needs to mark untrusted content


class MeshBus:
    """Routes messages between registered agents."""

    def __init__(self, gate=None):
        self._agents = {}  # agent name -> Agent instance
        # Security lane (issues #5, #14): every message goes through the Gate first.
        # None = no checks (only for tests/demos of an unprotected mesh).
        self.gate = gate

    def register(self, agent):
        self._agents[agent.name] = agent

    def send(self, message: Message) -> bool:
        """Deliver `message` to its recipient. Returns True if it was delivered.

        The Gate refuses quarantined senders, rate-limited senders and risky content
        (and logs every decision). When it masks a leaked secret, the redacted copy
        is what gets delivered.
        """
        if self.gate is not None:
            message = self.gate.process(message)  # None = blocked
            if message is None:
                return False
        recipient = self._agents.get(message.recipient)
        if recipient is None:
            return False
        recipient.receive(message)
        return True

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
    # TODO: add a taint label field once guardrails needs to mark untrusted content


class MeshBus:
    """Routes messages between registered agents."""

    def __init__(self):
        self._agents = {}  # agent name -> Agent instance

    def register(self, agent):
        # TODO: store the agent so it can receive messages
        pass

    def send(self, message: Message):
        # TODO: run message through the Gate (guardrails lane) before delivering,
        # then call the recipient agent's receive() method
        pass

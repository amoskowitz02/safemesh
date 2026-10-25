# Lane: Mesh + Agents + RAG (Adam)
# Tracks which agents exist and what they can do.

from dataclasses import dataclass


@dataclass
class AgentCard:
    """Describes one agent: its name and what it's capable of."""
    name: str
    capabilities: list


class Registry:
    """Where agents publish their AgentCard so others can find them by capability."""

    def __init__(self):
        self._cards = {}  # agent name -> AgentCard

    def publish(self, card: AgentCard):
        # TODO: add the card to the registry
        pass

    def find_by_capability(self, capability: str):
        # TODO: return every AgentCard that lists this capability
        pass

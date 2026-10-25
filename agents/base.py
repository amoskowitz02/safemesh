# Lane: Mesh + Agents + RAG (Adam)
# Base class every agent type inherits from.

from abc import ABC, abstractmethod


class Agent(ABC):
    """Every agent in the mesh is one of these. Subclass it for each agent type."""

    def __init__(self, name: str):
        self.name = name

    @abstractmethod
    def receive(self, message):
        """Handle an incoming message. Subclasses implement their own logic here."""
        raise NotImplementedError

# Lane: Mesh + Agents + RAG (Adam)
# The Research Q&A agent: answers questions using the document store.

from agents.base import Agent


class RetrieverAgent(Agent):
    """Answers a question by retrieving relevant chunks and composing a response."""

    def __init__(self, name: str, document_store):
        super().__init__(name)
        self.document_store = document_store

    def receive(self, message):
        # TODO: retrieve relevant chunks from self.document_store for message.content,
        # then build and return an answer
        pass

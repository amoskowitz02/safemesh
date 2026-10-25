# Lane: Mesh + Agents + RAG (Adam)
# Basic RAG document store: chunk documents, embed them, retrieve by similarity.

from dataclasses import dataclass


@dataclass
class Chunk:
    """One chunk of a source document."""
    doc_id: str
    text: str
    vector: list = None  # filled in once chunks are embedded


class DocumentStore:
    """Holds chunks and retrieves the most relevant ones for a query."""

    def __init__(self):
        self._chunks = []

    def add_document(self, doc_id: str, text: str):
        # TODO: split text into chunks, embed each one, append to self._chunks
        pass

    def retrieve(self, query: str, top_k: int = 5):
        # TODO: embed the query, return the top_k most similar chunks
        pass

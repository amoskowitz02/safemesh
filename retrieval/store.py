# Lane: Mesh + Agents + RAG (Adam)
# Real chromadb-backed document store: chunks documents by paragraph and
# lets chromadb's local embedding function handle embedding + similarity
# search (no API key, no per-query cost). When a Gate is attached, screens
# documents at ingestion time and retrieved chunks at retrieval time -
# closing the gap flagged since the 10/25 planning call, where RAG
# ingestion/retrieval weren't classified at all.

import logging
from dataclasses import dataclass
from pathlib import Path

import chromadb

log = logging.getLogger("safemesh.retrieval")

DEFAULT_PERSIST_DIR = str(Path(__file__).parent / "chroma_db")
DEFAULT_COLLECTION = "safemesh_kb"


@dataclass
class Chunk:
    """One chunk of a source document - shaped for guardrails.gate.Gate.filter_chunks()."""
    doc_id: str
    text: str
    vector: list = None  # chromadb manages embeddings internally; unused directly here


class DocumentStore:
    """Holds document chunks in a real chromadb collection and retrieves the most relevant ones for a query."""

    def __init__(self, persist_directory: str | None = DEFAULT_PERSIST_DIR, gate=None, collection_name: str = DEFAULT_COLLECTION):
        """
        :param persist_directory: where chromadb stores its data on disk, so
            the knowledge base survives a restart - None uses an ephemeral
            in-memory client instead (handy for tests, no state left behind).
        :param gate: a guardrails.gate.Gate - None bypasses screening entirely
            (only for tests/demos of an unprotected store).
        """
        self._gate = gate
        client = chromadb.Client() if persist_directory is None else chromadb.PersistentClient(path=persist_directory)
        self._collection = client.get_or_create_collection(collection_name)

    def add_document(self, doc_id: str, text: str) -> bool:
        """
        Chunk `text` into paragraphs and store them. If a Gate is attached,
        screens the document first - a blocked document is never stored at
        all (returns False); a flagged-but-allowed one is stored with
        secrets already redacted.
        :return: whether the document was actually stored.
        """
        if self._gate is not None:
            screened = self._gate.screen_document(doc_id, text)
            if screened is None:
                log.warning("document %s blocked at ingestion, not stored", doc_id)
                return False
            text = screened

        title = next((line.strip() for line in text.splitlines() if line.strip()), doc_id)
        paragraphs = [p.strip() for p in text.split("\n\n") if p.strip()]
        if not paragraphs:
            return True

        ids, documents, metadatas = [], [], []
        for i, paragraph in enumerate(paragraphs):
            # Every chunk after the first gets the doc's title prefixed, so
            # a chunk retrieved on its own doesn't lose which document (and
            # which policy) it actually came from.
            chunk_text = paragraph if i == 0 else f"{title} — {paragraph}"
            ids.append(f"{doc_id}:{i}")
            documents.append(chunk_text)
            metadatas.append({"doc_id": doc_id, "title": title})

        # upsert, not add: re-ingesting the same doc_id (e.g. every startup)
        # replaces its chunks instead of erroring on duplicate ids.
        self._collection.upsert(ids=ids, documents=documents, metadatas=metadatas)
        return True

    def load_directory(self, directory: str) -> dict:
        """Ingests every .txt file in `directory` as one document (doc_id = filename stem)."""
        results = {}
        for path in sorted(Path(directory).glob("*.txt")):
            results[path.stem] = self.add_document(path.stem, path.read_text())
        return results

    def retrieve(self, query: str, top_k: int = 5) -> list:
        """
        Embeds `query` and returns the top_k most similar chunks as real
        Chunk objects. If a Gate is attached, runs them through
        gate.filter_chunks() first - a poisoned chunk is dropped/redacted
        before anything downstream ever sees it.
        """
        if self._collection.count() == 0:
            return []

        results = self._collection.query(query_texts=[query], n_results=top_k)
        docs = results["documents"][0] if results["documents"] else []
        metas = results["metadatas"][0] if results["metadatas"] else []
        chunks = [Chunk(doc_id=meta.get("doc_id", "unknown"), text=text) for text, meta in zip(docs, metas)]

        if self._gate is not None:
            chunks = self._gate.filter_chunks(chunks, recipient="retriever")

        return chunks

# Lane: Mesh + Agents + RAG (Adam)
# Flow A's first step: fetches raw chunks (deterministic, one call - the
# search-vs-no-search reasoning already happened in Orchestrator), then
# always chains to Summarizer and Citation before replying. No LLM call of
# its own anymore - it's a fixed pipeline, not an agentic decision-maker.

import json

from agents.base import Agent


class RetrieverAgent(Agent):
    """Fetches document chunks, then hands them through Summarizer and Citation."""

    def __init__(self, name: str, document_store):
        super().__init__(name)
        self.document_store = document_store

    def receive(self, message):
        chunks = self.call_tool(self.document_store.retrieve, message.content)
        if isinstance(chunks, Exception):
            return f"(retrieval failed: {chunks})"
        if not chunks:
            # Nothing matched, or everything got filtered out by the Gate
            # (e.g. every retrieved chunk looked poisoned) - either way,
            # there's nothing safe to summarize.
            return "I couldn't find anything relevant to answer that."

        digest = self.call_agent("summarizer", "\n".join(c.text for c in chunks), timeout=30.0)
        if isinstance(digest, Exception):
            return f"(summarization failed: {digest})"

        payload = json.dumps({"digest": digest, "chunks": [c.text for c in chunks]})
        verified = self.call_agent("citation", payload, timeout=30.0)
        if isinstance(verified, Exception):
            return f"(citation check failed: {verified})"

        return verified

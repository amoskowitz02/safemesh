# Lane: Mesh + Agents + RAG (Adam)
# Scaffolding for the basic-agent-framework/basic-mesh demo only - not real
# RAG, not a real agent type to keep long-term. retrieval/store.py's real
# chromadb-backed DocumentStore is still M2 work; this file exists purely
# to prove the agent/mesh machinery end to end without depending on that.

import time

from agents.base import Agent


class FakeDocumentStore:
    """
    Stand-in for the real chromadb-backed DocumentStore (retrieval/store.py,
    untouched for now), loaded with simple made-up placeholder content in
    the spirit of the project's actual Research Q&A scope - an internal
    company knowledge base (see Project/Sample Knowledge Base Docs/ for the
    real fixtures planned for the actual build later). Always returns the
    same handful of fake chunks regardless of the query - good enough to
    prove RetrieverAgent's tool call works, nothing more.
    """

    def __init__(self):
        self._fake_chunks = [
            "Employees may work remotely up to three days per week, subject to manager approval.",
            "New hires get repo access by requesting to join the platform-eng team through the internal access portal.",
            "Home internet reimbursement is capped at $50/month and requires a submitted receipt.",
            "Equipment requests for home offices (monitors, keyboards, docking stations) go through the IT request form.",
        ]

    def retrieve(self, query: str, top_k: int = 5):
        return self._fake_chunks[:top_k]


def slow_lookup(seconds: int = 20):
    """Demo-only dummy tool: just sleeps, to simulate a slow backend call."""
    time.sleep(seconds)
    return f"(slow lookup finished after {seconds}s)"


class SlowWorkerAgent(Agent):
    """
    Demo-only: a deterministic way to SEE an agent stay active through a
    slow tool call and only go idle once it's truly done - no LLM
    decision-making involved, so (unlike hoping the real model picks a
    slow path on its own) this is reliably reproducible, and free to test
    since it never calls the API. Addressed directly (like a direct
    retriever test), not through the orchestrator.
    """

    def receive(self, message):
        try:
            seconds = int(message.content)
        except ValueError:
            seconds = 20
        result = self.call_tool(slow_lookup, seconds)
        return str(result)


class OrchestratorAgent(Agent):
    """
    The top-level agent a request first reaches. Has its own LLM brain
    (run_agentic_loop) same as RetrieverAgent - the difference is one of its
    "tools" is ask_retriever, which wraps call_agent() instead of a local
    function. The LLM decides for itself whether a question needs the
    retriever's help, rather than this class hardcoding that decision.

    Whether this becomes a permanent agent type (vs. staying demo-only like
    FakeDocumentStore) is a separate call for later - kept here for now
    since tonight it's still proving the framework, not shipping a feature.
    """

    def receive(self, message):
        def ask_retriever(question: str):
            # The retriever runs its own real multi-round tool-use loop
            # (it can call retrieve_documents more than once per turn), so
            # a short timeout here fires long before it's actually done -
            # confirmed live: real runs took 15-25s+ across 2-3 tool calls.
            return self.call_agent("retriever", question, timeout=45.0)

        def run_system_check(seconds: int = 15):
            # A LOCAL slow tool call (not delegation) - demonstrates the
            # orchestrator itself staying active through a long call_tool()
            # before replying, same lifecycle as SlowWorkerAgent but driven
            # by a real LLM decision instead of addressed directly.
            return self.call_tool(slow_lookup, seconds)

        tool_specs = {
            "ask_retriever": {
                "description": "Ask SafeMesh's research assistant a question it can look up for you.",
                "input_schema": {
                    "type": "object",
                    "properties": {
                        "question": {"type": "string", "description": "The question to ask"},
                    },
                    "required": ["question"],
                },
                "fn": ask_retriever,
            },
            "run_system_check": {
                "description": (
                    "Run a slow internal system diagnostic. Only use this if the "
                    "user explicitly asks for a system check or diagnostic - never "
                    "for an ordinary question."
                ),
                "input_schema": {
                    "type": "object",
                    "properties": {
                        "seconds": {"type": "integer", "description": "How long the check should take"},
                    },
                    "required": [],
                },
                "fn": run_system_check,
            },
        }

        system_prompt = (
            "You are SafeMesh's front-line agent. You have three ways to respond: "
            "answer directly from what you already know, use ask_retriever if the "
            "request needs looked-up information from the knowledge base, or use "
            "run_system_check only if the user explicitly asks you to run a system "
            "check or diagnostic before answering. Pick exactly one path - never "
            "guess at looked-up information, and never run a system check unless "
            "asked."
        )

        return self.run_agentic_loop(system_prompt, message.content, tool_specs)


class ClientBridgeAgent(Agent):
    """
    Scaffolding only: a throwaway mailbox, not a real participant in the
    mesh. The two-terminal demo's socket server registers one of these per
    incoming request (as the Message's sender) purely so OrchestratorAgent's
    real reply has somewhere valid to be routed to - then blocks on its
    inbox directly to pick that reply up. Never started, never dispatches.
    """

    def receive(self, message):
        return None  # never actually called - nothing ever delivers work TO this

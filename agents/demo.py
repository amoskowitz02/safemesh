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


class FakeJobTracker:
    """
    Stand-in for a "research job" status system - unlike FakeDocumentStore,
    this one is a PERMANENT placeholder, not headed for a real swap later.
    Nothing else in SafeMesh produces real async research jobs to track;
    this exists purely so StatusAgent has a second, genuinely fake tool to
    contrast against its real one (check_mesh_status). Same category as
    SlowWorkerAgent: demo infrastructure, not a feature in progress.
    """

    def __init__(self):
        self._fake_jobs = {
            "job-104": "complete",
            "job-205": "in progress",
            "job-311": "queued",
            "job-412": "complete",
        }

    def lookup(self, job_id: str) -> str:
        return self._fake_jobs.get(job_id, "no job found with that id")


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
            # Retriever is now a deterministic fetch -> summarize -> verify
            # pipeline (3 internal hops), not its own agentic loop - give it
            # enough room for all three real LLM calls to finish.
            return self.call_agent("retriever", question, timeout=90.0)

        def ask_status(question: str):
            # Flow B: entirely separate from ask_retriever - StatusAgent
            # handles both fake research-job status and real mesh health
            # itself, picking between its own two tools.
            return self.call_agent("status", question, timeout=30.0)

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
            "ask_status": {
                "description": (
                    "Ask about the status of a previously-requested research job, or "
                    "about the mesh/system's own live health (how many agents are "
                    "running, queued, etc.) - not for ordinary content questions."
                ),
                "input_schema": {
                    "type": "object",
                    "properties": {
                        "question": {"type": "string", "description": "The status question to ask"},
                    },
                    "required": ["question"],
                },
                "fn": ask_status,
            },
        }

        system_prompt = (
            "You are SafeMesh's front-line agent. You have three ways to respond: "
            "answer directly from what you already know, use ask_retriever if the "
            "request needs looked-up information from the knowledge base, or use "
            "ask_status if the request is about the status of a research job or "
            "about the mesh/system's own health rather than about document content. "
            "Pick exactly one path - never guess at looked-up information, and "
            "never treat a content question as a status question or vice versa."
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

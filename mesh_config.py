# Lane: Mesh + Agents + RAG (Adam)
# Shared mesh construction config: the per-type instance caps and agent
# factories, used by both run_mesh.py (three-terminal demo) and gui/app.py's
# in-process live-demo mode, so the two never drift apart.
# AI Assistance: Code and wording co-developed with Claude (Anthropic); analysis, review, and testing are Adam Moskowitz's own.

from agents.citation import CitationAgent
from agents.demo import FakeJobTracker, OrchestratorAgent, SlowWorkerAgent
from agents.retriever import RetrieverAgent
from agents.status import StatusAgent
from agents.summarizer import SummarizerAgent

KNOWLEDGE_BASE_DIR = "retrieval/knowledge_base"

# 7x4 demo grid: Orchestrator gets 2 columns (8 slots), every other type gets
# 1 column (4 slots) - 28 cells total, chosen so the live mesh-grid visual
# fills exactly with no empty padding.
CAPS = {
    "orchestrator": 8,
    "retriever": 4,
    "summarizer": 4,
    "citation": 4,
    "status": 4,
    "slow_worker": 4,
}


def build_factories(document_store):
    """Agent factories, parameterized on the one shared DocumentStore instance."""
    return {
        "retriever": lambda: RetrieverAgent("retriever", document_store),
        "orchestrator": lambda: OrchestratorAgent("orchestrator"),
        "slow_worker": lambda: SlowWorkerAgent("slow_worker"),
        "summarizer": lambda: SummarizerAgent("summarizer"),
        "citation": lambda: CitationAgent("citation"),
        "status": lambda: StatusAgent("status", FakeJobTracker()),
    }

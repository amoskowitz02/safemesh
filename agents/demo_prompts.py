# Lane: Mesh + Agents + RAG (Adam)
# Scaffolding for the basic-agent-framework/basic-mesh demo only. Canned
# prompts for the three testing modes: hitting RetrieverAgent directly (to
# prove its tool call works on its own), hitting OrchestratorAgent (to
# prove it genuinely decides whether to delegate to the retriever), and
# hitting SlowWorkerAgent (to watch the active -> idle -> cold lifecycle on
# a deterministic, free-to-run slow tool call instead of hoping the real
# model picks a slow path).
#
# Content matches FakeDocumentStore's placeholder internal-company-
# knowledge-base chunks (agents/demo.py) - see Project/Sample Knowledge
# Base Docs/ for the real fixtures planned for the actual build later.

RETRIEVER_PROMPTS = [
    "How many days a week can I work remotely?",
    "How do I get repo access as a new hire?",
    "What's the reimbursement cap for home internet?",
]

# Exactly one per orchestrator behavior, so running all three actually
# demonstrates it's a real decision each time, not a hardcoded path:
MESH_PROMPTS = [
    "Hi, who are you?",                                        # answers directly, no tool
    "How do new hires get access to the platform-eng repo?",   # Flow A: ask_retriever -> Summarizer -> Citation
    "What's the status of job-104?",                            # Flow B: ask_status -> StatusAgent
]

# Straight to StatusAgent - mirrors RETRIEVER_PROMPTS, one real job-status
# question and one real mesh-health question (its two different tools).
STATUS_PROMPTS = [
    "What's the status of job-311?",
    "How many agents does the mesh currently have active, and how many are queued?",
]

# Seconds to sleep - any of these works, pick one to see a short vs. longer
# hold of the slot before it goes idle.
SLOW_WORKER_PROMPTS = [
    "5",
    "20",
]

# M2 Milestone Submission

Per the course's Milestone Submission requirements, your program must provide
basic functionality including:

1. Reading in and storing your data in a meaningful way
2. Providing some limited set of interactions for the user that utilizes the data
3. Providing some basic output to the user in response to their interactions

A GUI is **not** required to be active yet for this checkpoint (confirmed by
the professor in class) - the course's full GUI/interactive-elements/advanced-
modules rubric applies to the final submission, not this one. See `README.md`
for setup and exact run commands for every lane.

## Mesh + Agents + RAG (Adam)

**1. Data read in and stored:** `retrieval/store.py`'s `DocumentStore` is a
real chromadb collection (local embeddings, persisted to disk in
`retrieval/chroma_db/` - no API key or per-query cost). `retrieval/
knowledge_base/` has 10 real documents (HR, Finance, IT, Engineering, Support
topics) that get chunked by paragraph and loaded in at startup - not
hardcoded fake data.

**2. Limited interactions that use the data:** `run_mesh.py` +
`send_request.py` (three-terminal demo, see `README.md`) let a user ask a
real question and get it routed through a mesh of agents - `Orchestrator`
decides whether it's a content question (→ `Retriever` → `Summarizer` →
`Citation`) or a status question (→ `StatusAgent`), and the mesh enforces
per-type instance caps with real queueing under load (`stress_test.py`
demonstrates this directly).

**3. Basic output:** the user gets back a real, composed answer sourced from
the actual retrieved/verified document content (or a real status answer),
printed to the console.

**Bonus, not required for this checkpoint but already working:** a real
`Gate` (Guardrails lane's) is wired into both message delivery (`MeshBus`)
and RAG ingestion/retrieval (`DocumentStore`) - a real prompt-injection
attempt sent to the mesh gets blocked before any agent sees it, and a
planted secret in a corrupted document gets redacted rather than stored
verbatim. 162 automated tests cover this lane (`tests/`).

## Guardrails + Red Team (Anvesh)

*(Anvesh - add what your lane contributes to the milestone bar above: what
data you're reading/storing, what a user can do with it, what output they
see. See `README.md`'s "How to Run" section for your lane's commands.)*

## GUI + Data/Logging (Pratham)

*(Pratham - same as above: what's working right now, even if it's not the
full GUI yet. The milestone doesn't require the GUI to be active, so partial/
in-progress work is fine to describe here.)*

## Repo

https://github.com/amoskowitz02/safemesh (private - the final submission is
what gets made public, not this one)

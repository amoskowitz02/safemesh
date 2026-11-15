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

**1. Data read in and stored:** three sets of files are read from disk.
`redteam/dataset.csv` holds 62 messages hand-labelled with a category and an
expected danger level (0-4), split into tuning and test rows.
`redteam/poisoned_docs/` holds 5 corrupted documents, each with one planted
attack, and is read alongside the 10 clean documents in
`retrieval/knowledge_base/`. The detection rules (keyword lists, secret
patterns, the severity rubric) live in `classifiers/questions.py`. While the
program runs, the `Gate` keeps every decision it makes (sender, level,
action, reason, scores) in memory, and the `QuarantineManager` keeps each
sender's strikes. Decisions are also handed to `storage/log.py`'s
`DecisionLog.record()`; that class's SQLite writes are the GUI/Data lane's
part and aren't implemented yet, so nothing is saved to a database today.

**2. Limited interactions that use the data:** `uv run -m guardrails` is a
prompt where a user types any message (or a document, or a tool call) and
changes sender with `/as`. `uv run -m redteam` runs the 10 scripted attacks,
with `--off` to compare against no security. `uv run -m redteam.poisoned`
puts the poisoned and clean documents through the ingestion check.
`uv run -m redteam.evaluate` scores the Gate on the labelled dataset, and
`uv run -m redteam.stress` fires attacks and normal traffic from 24 threads
at once. `uv run -m redteam.live_demo` offers the same in a browser.

**3. Basic output:** for each typed message the user sees the danger level
(NONE to CRITICAL), the action taken (delivered, flagged, secret masked,
blocked, sender quarantined), the reason, the three scores, and the sender's
strike count. The attack suite prints one row per attack with caught or got
through and expected versus given level. The evaluation prints precision,
recall and a 5x5 confusion matrix with the missed rows listed.

**Results right now, keyword rules only (no API key):** 10/10 attacks caught
and rated at the expected level with security on, 0/10 with it off; 5/5
poisoned documents blocked or masked and 10/10 clean documents stored
unchanged; on the 62 labelled messages, 100% blocking precision (no normal
message blocked) and 77% recall on HIGH/CRITICAL, with the misses being
reworded attacks and off-topic chat; 7/7 stress checks pass.

**Not done yet:** the Jev classifier is written against the real
`typesafe-sdk` and tested with a fake client, but has not been run against
the live service (issue #12, waiting on a `TYPESAFE_API_KEY`). The mesh's
Gate uses the keyword rules until then.

## GUI + Data/Logging (Pratham)

*(Pratham - same as above: what's working right now, even if it's not the
full GUI yet. The milestone doesn't require the GUI to be active, so partial/
in-progress work is fine to describe here.)*

## Repo

https://github.com/amoskowitz02/safemesh (private - the final submission is
what gets made public, not this one)

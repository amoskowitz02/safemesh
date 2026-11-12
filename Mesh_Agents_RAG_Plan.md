# Mesh + Agents + RAG — Design Plan (Adam's lane)

Draft for review before sending to the team. Covers how each piece of this lane
works and what I plan to import to build it. Nothing here is implemented yet —
every file in `mesh/`, `agents/`, and `retrieval/` is still stubs (`pass` +
`# TODO`); this is the plan those stubs get filled in from, one function at a
time per the team's AI-use workflow (see `CONTRIBUTING.md`).

## 1. Agents (`agents/`)

**How it works:** every agent subclasses `Agent` (`agents/base.py`) and
implements `receive(message)` — that's the one entry point the rest of the
mesh calls. Right now `RetrieverAgent` (`agents/retriever.py`) is the only
concrete agent type: it answers a question by calling `DocumentStore.retrieve()`
and composing a reply from the chunks that come back.

The open design question from the team checklist is whether agents need to be
**stateful**. They do: once an agent sends a request to another agent (or to a
tool) and needs the reply before it can keep going, it has to pause and resume
rather than run start-to-finish in one call.

**Agent identity is separate from a running agent instance.** An "instance" —
a live thread actually doing work — is the scarce resource: each agent type
has a hard cap (e.g. 10 concurrent instances of type B). Identity is cheap:
every agent a parent is working with has an `agent_id`, and that `agent_id`'s
context (whatever state it needs to pick back up where it left off) is just
data, sitting in storage. An instance only needs to exist while that agent is
*actively* doing something — idle-but-still-owned agents don't occupy a slot.

**Agent-to-agent calls are a job lease on an identity, not a held instance.**
When agent P (the parent / lead on a piece of work) needs help from an agent
of some type X:

- If P already owns an `agent_id` of type X *for this same task*, it keeps
  talking to that identity — whether or not an instance is currently running
  behind it.
- Otherwise P asks the mesh (the coordinator — see section 2) for a new
  instance of type X. The mesh spawns one (consuming one of type X's capped
  slots) and hands P a fresh `agent_id`. That's the lease: P owns this
  `agent_id` for this task, and no other agent can be routed to it.
- When that instance (C) finishes its current piece of work, it sends its
  result back to P. **It does not decide it's done.** C's running instance
  may get torn down shortly after (see section 2's warm-cache/cold-storage
  flow) to free its slot, but the *lease* stays open — P still owns
  `agent_id`. If P has a follow-up ("this part's wrong, redo it"), it sends
  it to the same `agent_id`; the mesh reloads that identity's stored context
  into a (possibly different) instance to keep going. Only when P is
  satisfied does it explicitly release the lease — that's what actually
  retires the identity and discards its stored context.
- This is a **tree**: one parent can have several `agent_id`s open at once
  (different subtasks, different children) and is responsible for reviewing
  and releasing each one; a child never unlinks itself.

Mechanically: a request/reply carries the `agent_id` and the parent's
address. The calling agent blocks on `queue.get(timeout=N)` waiting for a
reply tagged with that `agent_id`, with a timeout so it never hangs forever
(the "timeout handling" checklist item). A liveness check is a periodic
heartbeat on whichever instance is currently live for that `agent_id` —
reload latency itself (see section 2) is expected and isn't a liveness
failure, only a truly unresponsive live instance is. An identity's state is
roughly: *no instance* (context in cold storage, lease still open) →
*active* (instance running, doing P's work) → *awaiting P's review* (sent a
result, instance likely about to be reclaimed, lease still open) → either
*active* again (P sent a follow-up, context reloaded) or *retired* (P
released the lease, context discarded).

Tool calls (e.g. `RetrieverAgent` calling `DocumentStore.retrieve()`) are plain
synchronous Python calls inside the agent's own thread — no separate protocol
needed since the "tool" is just a method on an object the agent already holds.

**Modules/libraries:** standard library only — `threading` (the live instance's
thread), `queue` (inbox + timeout waiting), `uuid` (`agent_id`s), `dataclasses`
(already used for `Message`), `time`/`datetime` (timeouts, heartbeat, cache
TTLs). No external dependency needed for the agent runtime itself.

## 2. Mesh (`mesh/`)

**How it works:** the mesh is the **central coordinator** — this is really
what `MeshBus` (`mesh/bus.py`) and `Registry` (`mesh/registry.py`) need to
grow into, beyond today's exact-name routing. It owns three jobs: handing out
new leases, reloading existing ones, and managing the capped pool of actually-
running instances in between.

- **Instance cap, not an idle pool.** Each agent type gets a fixed max
  concurrent instance count (e.g. 10) — a `threading.Semaphore(10)` per type
  is a clean fit. There's no deque of pre-existing idle instances sitting
  around; an instance only exists while it's doing something.
- **New lease:** parent P requests type X. If a slot is free (semaphore
  acquired), the mesh spawns an instance, assigns it a fresh `agent_id`, and
  records the lease (`agent_id → owning parent`). If no slot is free, the
  request waits in a `queue.Queue` for that type until one frees up.
- **Warm cache, to avoid needless reboot churn:** when an instance finishes a
  piece of work and has no immediate follow-up, don't tear it down right
  away — keep it alive, holding its slot, for a short grace period (e.g.
  ~30s). If P's follow-up arrives in that window, it's answered with zero
  reload delay. If the window expires with nothing from P, the mesh
  serializes that `agent_id`'s context into **cold storage** (a plain dict,
  `agent_id → context`, for this project's scope) and releases the slot
  (semaphore release, so a queued request elsewhere can use it).
- **Reload:** when P sends a follow-up for an `agent_id` that's gone cold,
  the mesh acquires a slot (spawning or waiting, same as a new lease), boots
  a fresh instance — not necessarily the same physical instance that existed
  before — and loads the stored context into it. This has a real latency
  cost (the "reboot delay"), which is expected, not an error.
- **Release:** only P can retire a lease (`release(agent_id)`) — with one
  exception, see quarantine below.
- **Proposed fix for the Gate-coverage gap (needs the guardrails lane's
  sign-off, not decided unilaterally here):** since the mesh is already the
  single coordinator every agent-to-agent message passes through, route tool
  calls (e.g. `RetrieverAgent` → `DocumentStore.retrieve()`) through that same
  coordinator surface instead of leaving them as a direct, unchecked call. One
  checkpoint then covers both agent↔agent and agent↔tool traffic, and a given
  message only needs classifying once (the boundary between a sender's
  outbound and a receiver's inbound is the same event, not two). This is what
  would actually close the gap flagged in `README.md` — the Gate never
  touching `add_document()`/`retrieve()` — so it's worth raising with Anvesh
  before committing.
- **Open question, not decided — quarantine:** with identity split from
  instance, quarantining a corrupted `agent_id` might just be force-clearing
  its context (same action as `release`, but security-triggered and allowed
  to override the "only the parent releases" rule) plus marking it unusable
  so it can't be reloaded. What's genuinely unresolved: what happens to the
  parent's in-flight request when its child gets quarantined mid-task — does
  the parent get told explicitly ("your child was quarantined," not just a
  timeout), does the task just fail? That's a cross-lane call with Anvesh,
  whose `QuarantineManager` (`guardrails/quarantine.py`) is currently keyed by
  `agent_name` rather than `agent_id` — leaving this as a TODO, not a plan.
- Guard the semaphore/lease-table/cold-storage dict with a `threading.Lock`
  since multiple agents touch them concurrently once this is multi-threaded.
- Expose mesh state: a method returning a snapshot (active instances vs. cap
  per type, warm-cached count, cold-stored (leased-but-dormant) count, queue
  lengths, open parent→`agent_id` leases, recent entries from the storage
  lane's `DecisionLog`) that the GUI lane and an admin view can poll.

**Modules/libraries:** standard library only — `threading` (`Semaphore` for
the per-type cap, `Lock` for shared state, `Timer` for the warm-cache TTL),
`queue`, `uuid`, `dataclasses`. No external dependency here either.

## 3. RAG / Document Store (`retrieval/`)

**How it works:** `DocumentStore` (`retrieval/store.py`) holds `Chunk`s and
answers similarity queries for `RetrieverAgent`. This was already decided for
the Project Module Exploration deliverable: the backing module is **chromadb**,
a local embedded vector database — no server or account, it just writes to a
folder on disk via a `PersistentClient`.

**`add_document()` is a developer-only setup tool, not something agents can
call.** We build the knowledge base ourselves ahead of time (seed it with the
documents we want in scope) rather than giving any agent the ability to add
to it. The method stays in `DocumentStore` since it's genuinely useful for
seeding/test fixtures, but it's never exposed as a tool on `RetrieverAgent`
or any other agent — keeps the surface simple and matches that the only
planned attack scenario left in scope on this axis is a document *already*
planted in the store, not an agent writing one live.

- `add_document(doc_id, text)` (dev-only) → split `text` into chunks, call
  `collection.add()` passing each chunk's text plus a metadata dict built from
  `doc_id`. Chroma generates the embedding automatically — no separate
  embedding step to write.
- `retrieve(query, top_k)` (the only method agents actually use) → call
  `collection.query()` with the question text and `top_k`; Chroma returns the
  most semantically similar chunks with their metadata and similarity
  scores, which `RetrieverAgent` uses to compose its answer.

**Open question, not committed:** whether retrieval should be hybrid (vector
similarity plus a keyword/exact-match pass, not just Chroma's embeddings
alone). Not sure this is actually needed for the Research Q&A scope — flagging
it as a maybe/stretch idea rather than planning around it, so the team should
treat plain vector retrieval as the real plan unless we decide otherwise.

**Open gap, not resolved here** (flagged in `README.md`'s "Tool calls" section):
the Gate currently only checks messages on `MeshBus.send()`, not documents
going into `add_document()` or chunks coming out of `retrieve()`. Both planned
attack-suite scenarios (poisoned document, injected chunk) need one of those
two hooked up to actually get caught — needs a team decision, not something
this lane can decide alone since it crosses into the guardrails lane.

**Modules/libraries:** `chromadb` (the advanced data/processing module for this
lane), plus stdlib `dataclasses` for `Chunk`.

# Nov 8, 2026 — Sunday Regroup: Adam's Lane (Mesh + Agents + RAG)

This doc is for today's call — scroll through it live. It covers what I
actually built this weekend and why, not the original plan (that's diverged
enough that it's not worth walking through separately — what's below is the
current, accurate state).

## 1. What I built

- **A real agent runtime** (`agents/base.py`) — every agent type shares one
  base class: its own thread and inbox, a heartbeat/liveness check, working
  tool calls, and a real LLM "brain" (`run_agentic_loop`) that decides
  whether to call a tool or another agent, rather than hardcoded logic
  deciding for it.
- **A real mesh coordinator** (`mesh/coordinator.py`) — hands out a capped
  number of running instances per agent type, moves them through an
  active → warm → cold → reloaded lifecycle automatically, and (added
  tonight, after review) cascading cleanup and ownership checks so nothing
  lingers and nothing can address an agent it doesn't own.
- **Two real agent types**: `RetrieverAgent` (answers questions by calling a
  document-store tool) and `OrchestratorAgent` (the front door — its own LLM
  decides to answer directly, delegate to the retriever, or run a slow
  local check, depending on what's actually asked).
- **A full demo setup**: `run_mesh.py` (the running mesh + a live event
  log), `mesh_status.py` (a live table of active/cap/warm/cold/queued per
  type), `send_request.py` (canned + custom prompts), `stress_test.py`
  (fires concurrent load so you can actually see the cap/queueing enforced),
  and `lifecycle_demo.py` (drives one agent through the full lease →
  active → warm → cold → reload → release cycle on command, confirming each
  step against the live mesh instead of assuming it happened).

## 2. How it works

One real request, end to end: the orchestrator gets a question, its own LLM
decides it needs the retriever's help, asks the mesh for one. The mesh
either spawns a fresh capped instance or reactivates/reloads an existing
one. The retriever's own LLM decides to call its tool, gets a result,
replies. The orchestrator — which was genuinely blocked waiting, not
polling — wakes up the instant that reply arrives, composes the final
answer, and replies itself. Both agents then sit idle briefly in case of a
quick follow-up, then get cleaned up.

The core idea underneath all of it: an agent's **identity** (its lease) is
separate from a **running instance** (an actual thread). Instances are the
scarce, capped resource; an identity can sit "cold" — just its saved
context, no thread — and get reloaded later without losing continuity. A
lease is a small record, nothing more:

```python
@dataclass
class Lease:
    agent_id: str
    agent_type: str
    owner: str
    state: str  # "active" | "warm" | "cold"
    instance: Agent | None = None
    context: dict = field(default_factory=dict)
    warm_timer: threading.Timer | None = None
```

### Mesh status, live

`mesh_status.py` polls `coordinator.snapshot()` once a second over the same
socket `run_mesh.py` already serves, and redraws this table in place.
ACTIVE = currently doing work, WARM = idle but still holding its slot
(briefly, in case of a quick follow-up), COLD = idle and fully released
(context saved, no thread), QUEUED = requests waiting because that type is
at its cap. Two real snapshots captured while testing tonight:

**Under load** (`stress_test.py` firing 8 `slow_worker` requests against a
cap of 2, plus 2 real `retriever` calls):

| TYPE | ACTIVE | CAP | WARM | COLD | QUEUED |
|---|---|---|---|---|---|
| retriever | 2 | 3 | 0 | 0 | 0 |
| orchestrator | 0 | 3 | 0 | 0 | 0 |
| slow_worker | 2 | 2 | 0 | 0 | **6** |

Open leases (4): `d35df1ad… type=slow_worker owner=client-671ec709 state=active`, `15a0f7d5… type=slow_worker owner=client-3d3788f7 state=active`, `29d97b6c… type=retriever owner=client-0d573bc2 state=active`, `c10759bd… type=retriever owner=client-5a009f14 state=active`

`slow_worker` is pinned at its cap of 2 with 6 more genuinely queued —
proof the cap is enforced, not just configured.

**The cold→reload cycle** (`lifecycle_demo.py`, which deliberately holds a
lease open instead of releasing it right away, specifically so this is
observable): leased a `slow_worker` → confirmed `active` → sent it work,
confirmed `warm` → polled until it genuinely went `cold` (5s, using a
shortened test TTL) → sent a follow-up to the *same* lease id → confirmed
it reloaded and went `warm` again → released it → confirmed fully removed.

## 3. Decisions I made and why

- **Agents are LLM-driven, not hardcoded control flow.** Early on I had the
  orchestrator unconditionally forward to the retriever — caught that this
  isn't really "agentic" and rebuilt it so the model genuinely decides what
  to do each time, including whether to call another agent at all:

  ```python
  response = self.call_llm(messages=messages, system=system_prompt, tools=tools_param)
  if response.stop_reason != "tool_use":
      return final_text  # model chose to just answer
  # else: model chose a tool - could be a local function, or
  # ask_retriever, which just wraps call_agent("retriever", ...)
  ```

- **Agent-to-agent calls are a lease on an identity, not a held worker.** A
  parent can lose its child's live instance between turns (it goes cold to
  free the slot) without losing the conversation — cold storage keeps the
  context for a later reload.
- **Cascading release.** Closing a parent's lease now recursively closes
  everything it spawned, so a finished conversation doesn't leave orphaned
  agents sitting in the mesh's bookkeeping indefinitely:

  ```python
  def release(self, agent_id, owner):
      self._release_one(agent_id, expected_owner=owner)
      # ...tears this lease down, then finds every lease this agent
      # itself owns and recursively releases those too.
  ```
- **Ownership enforced at the routing layer, not just by convention.**
  Given the project's own theme (prompt injection, poisoned documents), a
  message can't address a lease it doesn't own — enforced once in `route()`,
  not trusted to every caller behaving.
- **Placeholder knowledge-base content stays generic** (made-up internal
  company policy snippets), not SafeMesh explaining its own internals —
  matches the actual Research Q&A scope; real documents are a later step.

## 4. Modules imported

- `anthropic` — the real LLM calls behind every agent's "brain."
- `python-dotenv` — loads the API key from a local, gitignored `.env`.
- Everything else is Python standard library (`threading`, `queue`, `uuid`,
  `socket`, `json`) — no RAG library yet, `chromadb` is still unbuilt
  (`retrieval/store.py` is a stub; `FakeDocumentStore` stands in for now).

## 5. Next steps

- Swap `FakeDocumentStore` for the real chromadb-backed store once that's
  built.
- Proposed (not built): route tool calls through the same checkpoint as
  agent-to-agent messages, so the Gate covers both — needs Anvesh's sign-off
  since it's his lane.
- Quarantine semantics for a corrupted lease — flagged as an open question,
  same cross-lane dependency.
- Hook the GUI into `coordinator.snapshot()` — already building the JSON
  status feed this would read from.

## 6. Blockers

- Gate/tool-call integration is blocked on Anvesh's classifier lane existing
  to hook into, independent of readiness on my side.
- Real RAG content depends on the team finalizing which documents the
  Research Q&A workflow should actually cover.

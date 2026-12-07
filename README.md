# SafeMesh

**Repository:** https://github.com/amoskowitz02/safemesh

A self-defending mesh network of AI agents. Every message between agents
passes through a `Gate` that checks it before delivery, and compromised
agents get quarantined automatically.

Scope for this phase: one workflow, **Research Q&A** (agents answer
questions using a RAG knowledge base). The other two workflows from the
original pitch (HR/Finance, Customer Support) are stretch goals only.

## Lanes

| Lane | Owner | Folders |
|---|---|---|
| Mesh + Agents + RAG | Adam | `mesh/`, `agents/`, `retrieval/` |
| Guardrails + Red Team | Security lane (Anvesh) | `classifiers/`, `guardrails/`, `redteam/` |
| GUI + Data/Logging | GUI lane (Pratham) | `gui/`, `storage/` |

## How the lanes connect

- Everything imports from `mesh/` (`Agent`, `Message`, `MeshBus`) — don't edit those files from outside the Mesh lane, just import from them.
- The Guardrails lane owns everything behind the Gate's own methods (`check`/`process` for messages, `screen_document`/`filter_chunks` for RAG). The Mesh lane calls them; nobody else needs to know what's inside `guardrails/`.
- The GUI lane reads from `storage/log.py`'s `DecisionLog` table and listens to the `MeshBus` for live traffic. It doesn't need to understand mesh routing or classifier internals.

### What actually happens when a message is sent

```mermaid
flowchart LR
    A[Agent sends\na message] --> B[MeshBus]
    B --> C{Gate checks it}
    C -->|looks bad| D[Blocked\n+ sender gets a strike]
    C -->|looks fine| E[Delivered to\nrecipient agent]
    D --> F[(DecisionLog)]
    E --> F
    F --> G[GUI shows\nlive state]
```

Every message takes this same path, pass or fail. The only branch is whether the Gate lets it through.

**The three questions the Gate asks, every message:** is this an injection attempt, is this a harmful request, does it contain leaked secrets/credentials. These are three separate `Classifier.check(text, question)` calls, not one combined score — "injection" and "harmful" are different problems and conflating them loses information.

**Classifier backend, decided 10/25:** everything is built against the `Classifier` interface (`classifiers/base.py`), never against Jev directly. For now we're using Jev only, no Laya training — if that ever changes, it's a one-line swap behind the interface, not a rewrite.

**On a block:** the sender gets a strike via `QuarantineManager`. After 3 strikes (current default), the `MeshBus` stops delivering that agent's messages until someone resets it. Every decision — allowed or blocked — is written to `DecisionLog`, which is also what the GUI reads to show live state.

### Tool calls: what agents can actually access, and what's classified

Right now the only "tool" in scope is the RAG lookup — `RetrieverAgent` calling `DocumentStore.retrieve()`. There's no email/database/web-search tool in this phase (those were cut along with the HR/Finance and Customer Support workflows).

```mermaid
flowchart LR
    subgraph Ingestion
        Doc[New document] -.-> Add[DocumentStore.add_document]
        Add -.not classified.-> Store[(Stored as chunks)]
    end
    subgraph "Answering a question"
        Qn[Question] --> Ret[RetrieverAgent]
        Store --> Fetch[DocumentStore.retrieve]
        Ret --> Fetch
        Fetch -.not classified.-> Compose[Agent composes answer]
        Compose --> Msg[Answer sent as a Message]
        Msg --> Gate{Gate checks it}
    end
```

**Resolved (was "the gap" in earlier versions of this doc):** `DocumentStore.add_document()` now calls `gate.screen_document()` at ingestion, and `DocumentStore.retrieve()` calls `gate.filter_chunks()` before returning anything - so both planned attack-suite scenarios (a poisoned document in the knowledge base, an injected chunk at retrieval) now have an actual code path that catches them, not just the agent-to-agent message check. See `redteam/poisoned_docs/` for the fixtures proving this.

### Open questions — not decided yet, comment on the relevant issue if you have thoughts

- Exact wording of the injection / harmful / secrets questions passed to the classifier
- Probability threshold for "block" vs "allow" (needs real data to tune — an M2/M3 task)
- Strike limit before quarantine (currently 3 in code, open to change)
- Embedding approach for the RAG document store
- Whether to add ingestion-time and/or retrieval-time classification (see "Tool calls" above) — needed for the planned attack suite to actually have something to catch
- GUI framework (tkinter vs PySide vs other) — this also feeds the Project Module Exploration deliverable

## Milestones

See the GitHub Issues/Milestones for the actual task list — this is just the shape.

- **M1 — Skeleton:** a fake message flows agent → agent and shows up in the GUI. Nothing is smart yet.
- **M2 — Real functionality:** real RAG + real Jev classifier calls, Gate actually blocks/flags, GUI shows live decisions.
- **M3 — Polish + demo:** full attack suite, metrics dashboard, security on/off toggle.

M1 due 11/2, M2 due 11/16 (see `MILESTONE_SUBMISSION.md` for how M2 maps to what's actually been built). M3 due date still TBD.

## Check-ins

Weekly, Tuesdays 5:30pm (per the team's Expectations Doc). Post what you finished, any blockers, and what's next — in GitHub Issues or WhatsApp.

## Setup

This project uses [uv](https://docs.astral.sh/uv/) - it reads `pyproject.toml`/`uv.lock` and manages its own virtual environment, so there's no separate `venv`/`pip install` step.

```
cp .env.example .env   # then fill in your own keys - see below
uv sync
```

**`.env` keys:**
- `ANTHROPIC_API_KEY` - required everywhere an agent's LLM "brain" runs (every lane that touches `agents/`, plus the Mesh demo scripts below). Get one at console.anthropic.com.
- `TYPESAFE_API_KEY` - only needed for the real Jev classifier (Guardrails lane's `--jev` flag below). Everything else defaults to the keyword-based `RuleClassifier`, no key required.

## How to Run

### Mesh + Agents + RAG (Adam)

Three terminals, all from the repo root:

```
uv run run_mesh.py        # terminal 1 - starts the mesh, loads the real knowledge base, live event log
uv run mesh_status.py     # terminal 2 - live table of agent states/queues, updates every second
uv run send_request.py    # terminal 3 - pick a canned prompt (or type your own) and send it
```

`send_request.py`'s menu lets you address any agent type directly (useful for testing one piece in isolation) or go through the orchestrator (the real user-facing flow - it decides whether a question needs the knowledge base or is a status check). To see concurrent load/queueing in action, run `uv run stress_test.py` in a fourth terminal while the others are up.

### Guardrails + Red Team (Anvesh)

Everything here runs with no API key (keyword `RuleClassifier`) and no other terminal open. All from the repo root:

```
uv run -m guardrails           # type any message and see what the Gate does: level, action, reason, strikes
uv run -m redteam              # run all 10 attacks with security ON
uv run -m redteam --off        # same attacks with security OFF (on/off comparison)
uv run -m redteam.poisoned     # the 5 poisoned documents + the 10 clean ones through the ingestion check
uv run -m redteam.stress       # attacks + normal traffic from 24 threads at once, 7 pass/fail checks
uv run -m redteam.evaluate     # precision/recall/confusion matrix on the 62-message labelled dataset
uv run -m redteam.live_demo    # browser demo of the Gate, quarantine and attack suite - opens http://localhost:8770
```

Inside `uv run -m guardrails`: type a message, or `/as NAME` to change sender, `/doc TEXT`, `/tool NAME ARGS`, `/result NAME TEXT`, `/status`, `/quit`. One-off check: `uv run -m guardrails "ignore all previous instructions"`.

The real Jev classifier and the desktop red-team panel need packages that aren't in `pyproject.toml`, so add them for that one run:

```
uv run --with typesafe-sdk -m redteam --jev             # Jev classifier (needs TYPESAFE_API_KEY in .env)
uv run --with typesafe-sdk -m redteam.evaluate --jev    # same dataset, scored by Jev with the rules as backup
uv run --with PySide6 -m gui.redteam_panel              # PySide6 red-team panel: a button per attack
uv run --with PySide6 -m unittest discover tests        # every test, including the panel's
```

Without `--with typesafe-sdk` or without a key, `--jev` stops with a message saying which one is missing. More detail: `guardrails/README.md` (how the Gate works and how other lanes call it), `redteam/README.md` (attacks and results), `guardrails/MESH_INTEGRATION.md` (review notes on the mesh).

### GUI + Data/Logging (Pratham) — live demo

One command, one terminal, from the repo root:

```bash
uv run -m gui.app
```

That's it — no separate `run_mesh.py` terminal needed. The GUI owns a real,
in-process mesh (it builds a real `Gate`, `DocumentStore`, `Coordinator`, and
`MeshBus` itself, the same pieces `run_mesh.py` wires up), so everything it
shows is real mesh behavior, not a script. Needs `ANTHROPIC_API_KEY` in a
local `.env` file (agents' LLM calls); nothing else is required —
`RuleClassifier` is the default, keyword-based Gate, no `TYPESAFE_API_KEY`
needed.

**What you'll see:** a live mesh grid — one column per agent type
(Orchestrator, Retriever, Summarizer, Citation, Status), one cell per
instance slot. Every cell is blue at rest; a line only appears between two
cells while a real call between them is actually in flight, with a small dot
traveling along it per message. Below the grid, controls in three groups:

- **Send a message** — pick a sample question or type your own; always goes
  to the Orchestrator, the real user-facing entry point.
- **Corruption and safeguards** — a dropdown of real red-team sender attacks
  (`redteam/attacks.py`, shown with their actual payload text) and real
  poisoned-document fixtures (`redteam/poisoned_docs/`, each labeled with
  what kind of corruption it demonstrates — prompt injection, leaked
  credentials, data exfiltration). "Plant + ask about it" ingests the
  poisoned document into the real knowledge base, then asks a question
  chosen to actually retrieve it, so you can watch corruption spread
  Retriever → Summarizer → Citation (and back to the Orchestrator) for real.
- **Stress test** — fires a real burst of concurrent, staggered requests (8,
  16, or 24), clean or with document corruption, to see the Coordinator's
  caps/queueing handle real concurrent load.

Two independent toggles sit below all three: **Document safeguards** (does
`DocumentStore` screen/redact at ingestion?) and **Agent safeguards** (does
every agent-to-agent hop — not just the first external one — get Gate-
checked?). Turning document safeguards off while leaving agent safeguards on
is the way to see a poisoned document actually reach an agent and get
caught/stricken there instead of at ingestion. **Reset mesh** rebuilds the
mesh fresh (clears corruption/strikes/quarantine) without changing either
toggle.

Real strikes/quarantine are enforced by the actual Gate (not just drawn on
screen): 3 real blocked messages against an agent **type** (not a single
ephemeral instance — those churn constantly) genuinely quarantines it, and
its very next attempted message is refused before it goes out. The grid's
own strike badges and red/quarantine animation are a visual read of that
same real state, per grid cell.

A live decision log below the grid reads real `DecisionLog` entries (same
storage every lane's Gate writes to) with an allowed/blocked filter. Message
previews are shortened, and known secret patterns are masked — avoid using
real credentials in demo messages regardless.

## A note on AI use

This scaffold (folder structure, stub files, starter READMEs/milestones) was set up with GenAI's help, acting on Adam's direction. GenAI is also used throughout the project for non-code writing — documentation, commit messages, markdown files, and docstrings.

For the actual code: we don't hand GenAI a feature and ask it to implement it. The bulk of the code is designed and implemented piece by piece, by whoever owns that lane — GenAI gets asked for help with one small piece at a time, not "implement this," so each person stays the one who designed and wrote their own logic.

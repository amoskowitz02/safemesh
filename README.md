# SafeMesh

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
- The Guardrails lane owns everything behind one function call: `gate.check(message)`. The Mesh lane calls it; nobody else needs to know what's inside `guardrails/`.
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

**The gap:** the Gate only sits on `MeshBus.send()` — agent-to-agent messages. It's never called from `DocumentStore.add_document()` or `DocumentStore.retrieve()`. So a document going *into* the knowledge base, and chunks coming *out* of it before an agent reads them, currently pass through completely unchecked. The Gate only catches something once the agent has already read the poisoned content and composed a reply.

This matters because it's exactly the two attacks already planned for the attack suite (Issue #15): a poisoned document planted in the knowledge base, and injected instructions inside a retrieved chunk. As scoped today, there's no hook in the code that could catch either one before the agent ingests it — only after, when it tries to send a reply. Worth deciding whether to add an ingestion-time check (on `add_document`) and/or a retrieval-time check (on `retrieve`, before the chunks reach the agent) — this was actually in the original pitch doc as the "ingestion gate" and "input screening" layers, just not carried into the current scaffold.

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

Current due dates on M1/M2 are placeholders. Actual dates for all three get locked in at the next team meeting (~6 weeks left in the semester, aiming for roughly one milestone per week with the last ~2 weeks reserved for testing/polish).

## Check-ins

Weekly, Tuesdays 5:30pm (per the team's Expectations Doc). Post what you finished, any blockers, and what's next — in GitHub Issues or WhatsApp.

## Setup

```
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```

`requirements.txt` is currently empty — add what you actually import as you go, don't pre-install things you're not using yet.

## A note on AI use

This scaffold (folder structure, stub files, starter READMEs/milestones) was set up with GenAI's help, acting on Adam's direction. GenAI is also used throughout the project for non-code writing — documentation, commit messages, markdown files, and docstrings.

For the actual code: we don't hand GenAI a feature and ask it to implement it. The bulk of the code is designed and implemented piece by piece, by whoever owns that lane — GenAI gets asked for help with one small piece at a time, not "implement this," so each person stays the one who designed and wrote their own logic.

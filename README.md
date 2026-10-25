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
| Guardrails + Red Team | Security lane | `classifiers/`, `guardrails/`, `redteam/` |
| GUI + Data/Logging | GUI lane | `gui/`, `storage/` |

## How the lanes connect

- Everything imports from `mesh/` (`Agent`, `Message`, `MeshBus`) — don't edit those files from outside the Mesh lane, just import from them.
- The Guardrails lane owns everything behind one function call: `gate.check(message)`. The Mesh lane calls it; nobody else needs to know what's inside `guardrails/`.
- The GUI lane reads from `storage/log.py`'s `DecisionLog` table and listens to the `MeshBus` for live traffic. It doesn't need to understand mesh routing or classifier internals.

### What actually happens when a message is sent

```mermaid
sequenceDiagram
    participant A as Sender Agent
    participant Bus as MeshBus
    participant Gate as Gate
    participant C as Classifier
    participant Log as DecisionLog
    participant Q as QuarantineManager
    participant R as Recipient Agent
    participant GUI as GUI

    A->>Bus: send(message)
    Bus->>Gate: check(message)
    Gate->>C: check(text, "injection?")
    Gate->>C: check(text, "harmful?")
    Gate->>C: check(text, "secrets?")
    C-->>Gate: probabilities
    alt flagged
        Gate->>Q: add_strike(sender)
        Gate->>Log: record(message, allowed=False, reason)
        Gate-->>Bus: blocked
    else clean
        Gate->>Log: record(message, allowed=True)
        Gate-->>Bus: allowed
        Bus->>R: receive(message)
    end
    GUI->>Log: recent()
    GUI->>Bus: listens for live traffic
```

**The three questions the Gate asks, every message:** is this an injection attempt, is this a harmful request, does it contain leaked secrets/credentials. These are three separate `Classifier.check(text, question)` calls, not one combined score — "injection" and "harmful" are different problems and conflating them loses information.

**Classifier backend, decided 10/25:** everything is built against the `Classifier` interface (`classifiers/base.py`), never against Jev directly. For now we're using Jev only, no Laya training — if that ever changes, it's a one-line swap behind the interface, not a rewrite.

**On a block:** the sender gets a strike via `QuarantineManager`. After 3 strikes (current default), the `MeshBus` stops delivering that agent's messages until someone resets it. Every decision — allowed or blocked — is written to `DecisionLog`, which is also what the GUI reads to show live state.

### Open questions — not decided yet, comment on the relevant issue if you have thoughts

- Exact wording of the injection / harmful / secrets questions passed to the classifier
- Probability threshold for "block" vs "allow" (needs real data to tune — an M2/M3 task)
- Strike limit before quarantine (currently 3 in code, open to change)
- Embedding approach for the RAG document store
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

This scaffold (folder structure, stub files, starter READMEs/milestones) was set up with Claude's (Anthropic) help, acting on Adam's direction. The actual implementation in each file is each teammate's own work — see your course's AI-use policy before relying on AI assistance for your own graded contributions.

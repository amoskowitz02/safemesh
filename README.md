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

## Milestones

See the GitHub Issues/Milestones for the actual task list — this is just the shape.

- **M1 — Skeleton:** a fake message flows agent → agent and shows up in the GUI. Nothing is smart yet.
- **M2 — Real functionality:** real RAG + real Jev classifier calls, Gate actually blocks/flags, GUI shows live decisions.
- **M3 — Polish + demo:** full attack suite, metrics dashboard, security on/off toggle.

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

# Mesh Simulation GUI: Plan

## Motivation

The current dashboard (`gui/app.py`) is close to a testing ground: you send one
message at a time, watch one reply come back, and see the mesh's live state
(agent leases, quarantine list, decision log). It proves the pieces work, but
it doesn't show the mesh *running* - continuous traffic, agents going
active/warm/cold under load, a security check doing its job against an actual
spreading threat. That's the gap this fills: a real, bounded simulation run,
with operator-level controls, built into the program itself (not a one-off
Claude artifact).

There's an earlier artifact from before any of this was built -
[SafeMesh Threat Demo](https://claude.ai/artifact/GW7P3b8frKGw9B6WRVqMoh) -
that's close to the right visual language (node grid, animated connectors,
corruption spreading, checkpoints blocking it). It was a scripted mockup with
no real mesh behind it. This plan is building the real version of that idea,
inside `gui/`.

## What it does

**Auto-traffic generator.** A control to start/stop a bounded simulation run,
with a rate selector:

- **Slow** - one request every ~5s. Spaced out enough that nothing queues;
  each request completes well before the next arrives.
- **Medium** - one request every ~2s. The mesh keeps up, but with little to
  no slack - minimal queueing if any.
- **Fast** - faster than the mesh can actually process. Requests pile up in
  the coordinator's queue and visibly wait their turn.

**Bounded run, not an infinite loop.** Stops automatically after whichever
comes first: a fixed number of iterations, or ~1 minute of wall-clock time.
When it stops, in-flight/queued requests are allowed to drain rather than
being killed outright (exact behavior TBD - see Open Questions).

**Live mesh visual.** The actual payoff:

- Agents grouped/separated visually by type (e.g. vertical lanes per agent
  type - orchestrator, retriever, summarizer, citation, status).
- Each node shows its real state: idle, active (currently handling a
  request), warm (recently finished, holding its slot), cold (fully released).
  This data already exists today via `coordinator.snapshot()`.
- Visible message flow: a request moving from one agent to the next, with
  some persisting visual link while two agents are actively communicating -
  not just a flash, something you can watch build up under load.

**Attack injection + security controls.** Buttons to fire one of the existing
red-team attacks (`redteam/attacks.py` already has these) into the live
simulation, and a toggle for the Gate itself (on/off). The same attack run
with the Gate on vs. off should visibly differ - corruption spreading through
the mesh unchecked with it off, versus getting caught and contained with it
on. This is effectively issues **#22** (attack-success-rate metrics) and
**#23** (security on/off toggle) done properly, with the corruption-spread
visualization layered on top - worth tracking against those two issues (or
filing a new one if this grows past their original scope).

## Real LLM calls, recorded once, replayed for the actual demo

Decision: use real LLM calls for the simulation (not synthetic/canned
traffic), but record a good run once and replay it for the actual class demo,
rather than re-running live every time.

Why: a live run at "fast" rate for a full minute could mean 100+ real
Anthropic API calls - real cost, and real latency variance that makes the
demo's timing unpredictable (a slow API response at the wrong moment looks
bad in front of the class). Recording once and replaying removes both
problems while staying fully authentic - nothing's faked, it's a real run of
the real mesh, just captured instead of re-triggered live.

**Design this around one idea from the start: separate generating events from
rendering them.** The GUI's animation/rendering code should only ever consume
a stream of timestamped events - it shouldn't care whether those events are
arriving live from the running mesh or being read back from a saved file.
Build it that way from day one and live vs. replay become two different
*sources* feeding the same pipeline, not two separate things to build.

**What needs capturing** (as JSON Lines - one event per line, timestamped):

- Lease/state snapshots - already available via `coordinator.snapshot()`,
  just needs polling at a GUI-smooth interval (e.g. every 250-500ms) during a
  recording session.
- Message-level events (sender, recipient, timestamp, blocked or not) - this
  one doesn't exist yet. `MeshBus.send()` has no event hook today; it needs a
  small addition so a recorder can subscribe to every message as it happens.
  This is the one real new piece of backend plumbing this feature needs.

**Replay mode** reads a saved file back and feeds it into the same rendering
code at the original pace (or sped up/slowed down).

## Where this lives

Inside the real program, not a separate artifact - either a new view/tab in
the existing `gui/app.py`, or a new module in `gui/` wired into the same
window. (Leaning toward "one GUI, multiple views" rather than a second,
competing GUI entry point, since the course requires *a* GUI as the program's
main interface - but this is Pratham's call to make on his own lane's file.)

## Tunable, not hardcoded

The exact numbers below are starting points, not final values - build them as
adjustable config (constants at the top of a file, a small settings dict,
whatever's simplest), not hardcoded deep in the logic. Once the mechanism
works, these get fine-tuned separately:

- The slow/medium/fast rate values (~5s / ~2s / faster-than-the-mesh-can-keep-up).
- The iteration count and/or time cap for auto-stop, and which one wins when
  both are set ("whichever comes first").
- What happens to in-flight/queued requests when the run auto-stops - drain
  naturally vs. cut off immediately.
- The exact set of attack buttons exposed (a subset of `redteam/attacks.py`'s
  existing suite, not necessarily all of it).

## Replay controls

Resolved: simple playthrough, plus a scrubbable timeline - click anywhere on
it to jump to that point in the recorded run. Nothing more elaborate (no
speed controls, no pause-frame-by-frame) needed.

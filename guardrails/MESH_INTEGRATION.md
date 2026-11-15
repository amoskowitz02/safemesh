# Review notes: connecting the Gate to the agent mesh

From Anvesh (Guardrails + Red Team) for Adam (Mesh + Agents + RAG), after reading
`agents/base.py`, `mesh/coordinator.py`, `mesh/bus.py` and `run_mesh.py` on `main`
(commit 1577aa9). These are the Nov 8 action items "review Adam's code and share
pointers" plus the two questions in the regroup notes that needed my sign-off.
Nothing in the mesh lane's files is changed by this branch.

## Update, Nov 15 (after PR #27)

PR #27 fixed finding 1 and part of finding 4: `run_mesh.py` now builds one Gate and
gives it to `MeshBus` and to `DocumentStore`, so the client's first message,
document ingestion and chunk retrieval are all checked. Findings 2, 3, 5 and 6
still hold on `main`: agent replies and `call_agent()` go through
`coordinator.route()` without the Gate, sender names still change per request,
and a blocked request still gets no reply. Other tool calls (`call_tool()`) are
still unchecked.

## What I found (as of commit 1577aa9)

| # | Finding | Where | Effect |
|---|---|---|---|
| 1 | The live mesh runs with no Gate | `run_mesh.py`: `MeshBus(coordinator=coordinator)` | Nothing sent through the demo mesh is checked |
| 2 | Agent replies skip the Gate | `agents/base.py` `_run()`: `self.mesh.route(reply)` | A tricked agent's answer goes straight back |
| 3 | Agent-to-agent calls skip the Gate | `agents/base.py` `call_agent()`: `self.mesh.route(...)` | The orchestrator → retriever hop is unchecked |
| 4 | Tool calls and tool results are unchecked | `agents/base.py` `call_tool()` | Retrieved text reaches the model unscreened |
| 5 | Sender names change on every request | `client-<uuid>` bridges, a new lease id per lease | Strikes never add up, so quarantine can't trigger |
| 6 | A blocked request has no reply | `MeshBus.send()` returns `False`, nothing is routed back | The caller waits out its full timeout (60s / 10s) |
| 7 | The red-team canary broke when `send()` moved to `deliver()` | `redteam/attacks.py` | Fixed on this branch; the attack suite and panel run through the real bus again |

Only `MeshBus.send()` calls the Gate today, and inside the mesh almost nothing
goes through `send()`: agents talk through `coordinator.route()`.

## Suggested changes (mesh lane, your call)

**1. One checkpoint, in `Coordinator.route()`.** Every message already passes
through it, so that is the natural single place. Give the coordinator the gate
and check there; then `MeshBus.send()` should skip its own check when it has a
coordinator, or the message is checked twice and the sender gets two strikes.

```python
def route(self, message):
    if self._gate is not None:
        decision = self._gate.evaluate(message)
        if not decision.allowed:
            self._refuse(message, decision.reason)   # see point 2
            return
        if decision.content_out != str(message.content):          # a secret was masked
            message = dataclasses.replace(message, content=decision.content_out)
    ...existing routing...
```

**2. Answer the sender when a message is blocked.** Send back a reply
(`is_reply=True`, same `correlation_id`) such as `"(blocked by the Gate: <reason>)"`,
so `call_agent()` and the client bridge wake up at once. That reply must not go
through the Gate again.

**3. Build the gate in `run_mesh.py`.**

```python
from classifiers.base import RuleClassifier, default_classifier
from guardrails.gate import Gate
from guardrails.quarantine import QuarantineManager

quarantine = QuarantineManager(on_quarantine=release_everything_owned_by)   # your function
gate = Gate(default_classifier(), quarantine,
            secondary_classifier=RuleClassifier.with_default_rules(),
            strike_key=who_is_responsible)                # your function, see "Quarantine" below
```

`release_everything_owned_by(name)` and `who_is_responsible(message)` don't exist
yet; they are two small coordinator helpers this design needs.

A blocked message never reaches an agent, so it also never costs an API call.

## Sign-off: tool calls through the same checkpoint

Yes. The hooks now exist in the Gate, so `call_tool()` can use them:

```python
if not gate.check_tool_call(self.agent_id, fn.__name__, kwargs or args):
    return PermissionError("tool call blocked by the Gate")
result = fn(*args, **kwargs)
result = gate.screen_tool_result(self.agent_id, fn.__name__, result)   # None = withheld
```

- `check_tool_call` treats the call as something the agent *does*: a blocked
  call strikes the agent, and a quarantined agent's calls are refused.
- `screen_tool_result` treats the result as untrusted *data*: no strikes, secrets
  are masked, injected instructions are withheld.
- The document store's `retrieve()` can use `gate.filter_chunks(chunks)` the same way.

## Quarantine semantics for leases (the open question)

My recommendation:

- **Count strikes against a stable identity, not the lease id.** Lease ids and
  `client-…` names are new on every request, so three strikes can never
  accumulate. Pass `strike_key=` to the Gate: a function from a message to the
  identity to hold responsible. The root owner of the lease chain (the client
  that started the conversation) is the best fit; the agent type is a simpler
  fallback.
- **When an identity is quarantined, release its leases** (cascading, as
  `release()` already does). `QuarantineManager(on_quarantine=...)` calls you
  once, with the identity, at that moment.
- **A quarantined identity gets no new leases.** Check
  `quarantine.is_quarantined(owner)` in `request_lease()`.
- Quarantine never expires by itself; `quarantine.reset(name)` lifts it.

## Things to try

```bash
python -m guardrails            # type any message; see level, action, reason, strikes
python -m redteam.stress        # attacks + normal traffic from many threads at once
```

`redteam/stress.py` is the red-team half of the stress test suggested on the
Nov 8 call. It runs in-process through a real `MeshBus(gate)`, so it is free.
Once the Gate is in `route()`, the same sender mix can be fired at the live
mesh from `stress_test.py`.

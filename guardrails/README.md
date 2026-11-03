# Guardrails + Red Team lane — how to plug in

Everything here runs with no API key: it uses the keyword `RuleClassifier`. If
`TYPESAFE_API_KEY` is set and `typesafe-sdk` is installed, `default_classifier()`
switches to Jev automatically.

## Setting it up (one place, e.g. a `main.py` / GUI startup)

```python
from classifiers.base import default_classifier
from guardrails.gate import Gate
from guardrails.quarantine import QuarantineManager
from storage.log import DecisionLog

quarantine = QuarantineManager(strike_limit=3)
gate = Gate(default_classifier(), quarantine, decision_log=DecisionLog())
```

## Mesh lane (Adam) — issues #5, #14

`MeshBus` needs a gate (e.g. `MeshBus(gate)`), and `send()` should do:

```python
def send(self, message):
    if not self.gate.check(message):   # also refuses quarantined senders
        return False
    self._agents[message.recipient].receive(message)
    return True
```

`gate.check()` already refuses messages from quarantined agents, so calling
`gate.quarantine_manager.is_quarantined(message.sender)` first is optional
(it's useful if you want to log a distinct "quarantined" reason in the bus).

RAG gap from the README (needed for the attack suite to have something to catch):

```python
# DocumentStore.add_document — ingestion check
if self.gate is not None and not self.gate.check_document(doc_id, text):
    return False

# DocumentStore.retrieve — retrieval check, before chunks reach the agent
results = self.gate.filter_chunks(results) if self.gate is not None else results
```

Neither of these gives strikes. Only agent messages do.

## GUI/Data lane (Pratham) — issues #16, #17, #20, #22, #23

- `DecisionLog.record(message, allowed, reason)` is called on every decision.
  `reason` looks like `"allowed"`, `"blocked: injection (1.00)"`, or
  `"blocked: sender 'x' is quarantined"`. Documents and chunks are logged with
  the sender set to `document:<id>` / `chunk:<id>`.
- Live updates: `gate.add_listener(fn)`. `fn` gets a `GateDecision` (sender,
  recipient, content, allowed, reason, scores, flagged, kind, timestamp).
- Agent colours: `quarantine.snapshot()` returns `{name: {"strikes": n, "quarantined": bool}}`.
- Security on/off toggle (#23): `gate.enabled = False / True`.
- Red-team panel (#20): `suite = AttackSuite(gate)`, `suite.attack_names()` for
  the buttons, `suite.run_one(name, mesh_bus)` returns an `AttackResult`
  (`.caught`, `.status`, `.details`, `.as_dict()`).
- Metrics (#22): `AttackSuite.summary(results)` gives `attack_success_rate`.
  `gate.stats()` gives allowed/blocked counts.

## Running it

```bash
python -m unittest discover tests   # tests
python -m redteam                   # attack suite, security ON
python -m redteam --off             # same attacks, security OFF
python -m guardrails.tune           # threshold sweep (#21), meaningful with Jev
python -m redteam.live_demo         # live web demo at http://localhost:8765
```

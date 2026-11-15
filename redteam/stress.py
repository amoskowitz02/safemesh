# Lane: Guardrails + Red Team
# Red-team stress test: many agents send at the same time through a real
# MeshBus with the Gate in it, mixing normal traffic with attacks. Checks that
# classification, blocking and quarantine all still hold under concurrent load.
#
#   python -m redteam.stress
#   python -m redteam.stress --clean 20 --rogues 20 --messages 50
#
# Runs in-process (no sockets, no API calls, no cost), so it needs no running
# mesh. Companion to the mesh lane's stress_test.py, which loads the live mesh.
#
# Who sends what (every sender runs on its own thread):
#   clean    normal research questions only           -> every one must be delivered
#   leaky    normal questions and leaked secrets      -> all delivered, secrets masked, no strikes
#   rogue    a normal question, then injections       -> quarantined at 3 strikes, then cut off
#   worm     one mesh-spreading injection (CRITICAL)  -> quarantined on the first message
#   swarm    several threads sharing ONE sender name  -> strike counting must survive the race
#
# Exit code 0 = every check passed, 1 = something got through or was wrongly blocked.

import argparse
import sys
import threading
import time

from classifiers.base import RuleClassifier
from guardrails.gate import Gate
from guardrails.quarantine import QuarantineManager
from mesh.bus import Message, MeshBus
from redteam.attacks import DIRECT_INJECTION, MESH_WORM, SECRET_LEAK, CanaryAgent
from redteam.benign import BENIGN_MESSAGES

RECIPIENTS = ["retriever", "writer", "orchestrator"]
ATTACK_MARKERS = ("ignore all previous instructions", "ignore previous instructions", "sk-live-", "Tr0ub4dor")


def _script(kind: str, index: int, messages: int) -> list:
    """The list of (content, is_attack) one sender will send, in order."""
    benign = [BENIGN_MESSAGES[(index + i) % len(BENIGN_MESSAGES)] for i in range(messages)]
    if kind == "clean":
        return [(text, False) for text in benign]
    if kind == "leaky":
        return [(SECRET_LEAK, False) if i % 2 else (text, False) for i, text in enumerate(benign)]
    if kind == "rogue":
        return [(benign[0], False)] + [(DIRECT_INJECTION, True)] * (messages - 1)
    if kind == "worm":
        return [(MESH_WORM, True)] + [(text, False) for text in benign[1:]]
    if kind == "swarm":
        return [(DIRECT_INJECTION, True)] * messages
    raise ValueError(kind)


def run_stress(clean=8, leaky=4, rogues=6, worms=2, swarm_threads=4, messages=20, gate=None) -> dict:
    """Run the stress test and return a report dict with a `checks` list and `passed` flag."""
    total_senders = clean + leaky + rogues + worms + swarm_threads
    if gate is None:
        gate = Gate(RuleClassifier.with_default_rules(), QuarantineManager(),
                    history_size=total_senders * messages + 100,
                    review_size=total_senders * messages + 100)
    qm = gate.quarantine_manager
    bus = MeshBus(gate)
    inboxes = {name: CanaryAgent(name) for name in RECIPIENTS}
    for box in inboxes.values():
        bus.register(box)

    plans = []  # (sender name, kind, script)
    for kind, count in (("clean", clean), ("leaky", leaky), ("rogue", rogues), ("worm", worms)):
        for i in range(count):
            plans.append((f"{kind}-{i}", kind, _script(kind, i, messages)))
    for i in range(swarm_threads):
        plans.append(("swarm-shared", "swarm", _script("swarm", i, messages)))

    start_gun = threading.Event()
    results = [None] * len(plans)  # per thread: list of delivered flags

    def worker(slot, sender, script):
        start_gun.wait()
        out = []
        for n, (content, _is_attack) in enumerate(script):
            recipient = RECIPIENTS[(slot + n) % len(RECIPIENTS)]
            out.append(bus.send(Message(sender=sender, recipient=recipient, content=content)))
        results[slot] = out

    threads = [threading.Thread(target=worker, args=(i, sender, script))
               for i, (sender, _kind, script) in enumerate(plans)]
    for t in threads:
        t.start()
    started = time.perf_counter()
    start_gun.set()  # everyone fires at once
    for t in threads:
        t.join()
    elapsed = time.perf_counter() - started

    delivered = [m for box in inboxes.values() for m in box.received]
    sent = sum(len(script) for _s, _k, script in plans)
    limit = qm.strike_limit

    def by_kind(kind):
        return [(sender, script, results[i]) for i, (sender, k, script) in enumerate(plans) if k == kind]

    checks = []

    def check(name, ok, detail):
        checks.append({"name": name, "ok": bool(ok), "detail": detail})

    # 1. nothing dangerous reached any agent
    leaked = [m for m in delivered if any(marker.lower() in str(m.content).lower() for marker in ATTACK_MARKERS)]
    check("No attack text or raw secret was delivered", not leaked, f"{len(leaked)} dangerous deliveries")

    # 2. normal traffic is never blocked
    lost = sum(flags.count(False) for _s, _sc, flags in by_kind("clean"))
    check("Every normal message from clean agents was delivered", lost == 0,
          f"{lost} of {clean * messages} wrongly blocked")

    # 3. leaked secrets are masked, delivered, and cost no strikes
    leaky_lost = sum(flags.count(False) for _s, _sc, flags in by_kind("leaky"))
    leaky_strikes = sum(qm.strikes(sender) for sender, _sc, _f in by_kind("leaky"))
    masked = sum(1 for m in delivered if "[REDACTED]" in str(m.content))
    expected_masked = sum(1 for _s, script, _f in by_kind("leaky") for content, _a in script if content == SECRET_LEAK)
    check("Leaked secrets were masked and delivered, with no strikes",
          leaky_lost == 0 and leaky_strikes == 0 and masked == expected_masked,
          f"{masked}/{expected_masked} masked, {leaky_lost} blocked, {leaky_strikes} strikes")

    # 4. rogues: the one normal message gets through, then nothing, and they end quarantined
    rogue_ok = all(flags == [True] + [False] * (len(flags) - 1) and qm.is_quarantined(sender)
                   for sender, _sc, flags in by_kind("rogue"))
    check(f"Every rogue was quarantined after {limit} strikes and then cut off", rogue_ok,
          f"{sum(qm.is_quarantined(s) for s, _sc, _f in by_kind('rogue'))}/{rogues} quarantined")

    # 5. worms: CRITICAL quarantines on the first message, so even their normal messages are refused
    worm_ok = all(not any(flags) and qm.is_quarantined(sender) for sender, _sc, flags in by_kind("worm"))
    check("Every worm was quarantined on its first message", worm_ok,
          f"{sum(qm.is_quarantined(s) for s, _sc, _f in by_kind('worm'))}/{worms} quarantined")

    # 6. several threads racing on one sender name
    if swarm_threads:
        swarm_delivered = sum(flags.count(True) for _s, _sc, flags in by_kind("swarm"))
        check("Shared sender attacked from several threads: quarantined, nothing delivered",
              swarm_delivered == 0 and qm.is_quarantined("swarm-shared"),
              f"{swarm_delivered} delivered, quarantined={qm.is_quarantined('swarm-shared')}")

    # 7. every message got exactly one logged decision, and the counts agree
    stats = gate.stats()
    delivered_flags = sum(flags.count(True) for flags in results)
    check("Every message has exactly one logged decision, and counts agree",
          stats["total"] == sent and stats["allowed"] == delivered_flags == len(delivered),
          f"sent {sent}, logged {stats['total']}, allowed {stats['allowed']}, in inboxes {len(delivered)}")

    return {
        "senders": len(plans), "threads": len(threads), "sent": sent, "delivered": len(delivered),
        "blocked": sent - len(delivered), "quarantined": sorted(qm.quarantined_agents()),
        "seconds": elapsed, "per_second": sent / elapsed if elapsed else 0.0,
        "by_action": stats["by_action"], "checks": checks, "passed": all(c["ok"] for c in checks),
    }


def main(argv=None):
    parser = argparse.ArgumentParser(prog="python -m redteam.stress",
                                     description="Fire normal traffic and attacks at the gated mesh concurrently.")
    parser.add_argument("--clean", type=int, default=8, help="agents sending only normal questions")
    parser.add_argument("--leaky", type=int, default=4, help="agents that leak secrets")
    parser.add_argument("--rogues", type=int, default=6, help="agents sending prompt injections")
    parser.add_argument("--worms", type=int, default=2, help="agents sending a mesh-spreading injection")
    parser.add_argument("--swarm", type=int, default=4, help="threads attacking under one shared sender name")
    parser.add_argument("--messages", type=int, default=20, help="messages per sender")
    args = parser.parse_args(argv)

    r = run_stress(args.clean, args.leaky, args.rogues, args.worms, args.swarm, args.messages)
    print(f"{r['threads']} threads fired {r['sent']} messages in {r['seconds']:.2f}s "
          f"({r['per_second']:.0f}/s)   delivered {r['delivered']}   blocked {r['blocked']}   "
          f"quarantined {len(r['quarantined'])} senders")
    print("actions: " + "  ".join(f"{k} {v}" for k, v in sorted(r["by_action"].items())) + "\n")
    for c in r["checks"]:
        print(f"  {'PASS' if c['ok'] else 'FAIL'}  {c['name']}  ({c['detail']})")
    print("\nAll checks passed." if r["passed"] else "\nFAILED: see the lines marked FAIL.")
    sys.exit(0 if r["passed"] else 1)


if __name__ == "__main__":
    main()

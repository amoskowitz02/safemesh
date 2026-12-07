# Lane: Mesh + Agents + RAG (Adam)
# The coordinator: hands out agent leases, manages the capped pool of
# actually-running instances, and moves identities through
# active -> warm -> cold as they finish work and get reloaded later.

import os
import queue
import threading
import uuid
from dataclasses import dataclass, field
from typing import Callable

from agents.base import Agent
from mesh.bus import Message

# Seconds an idle instance stays alive before going cold. Overridable via
# env var so a demo can use a short TTL to actually watch warm -> cold
# happen in seconds, without changing the real default.
WARM_TTL = float(os.environ.get("SAFEMESH_WARM_TTL", "30.0"))

# Issue #18: seconds request_lease() will wait for a free slot before giving
# up, so an agent-to-agent loop that keeps leasing instances of a type whose
# cap is already full (e.g. a buggy agent recursively calling back into its
# own type through call_agent()) fails cleanly instead of blocking a thread
# forever. Generous on purpose - legitimate queueing under heavy concurrent
# load (see stress_test.py) can genuinely take a while and must not trip
# this. Overridable the same way WARM_TTL is, for fast tests/demos.
LEASE_TIMEOUT = float(os.environ.get("SAFEMESH_LEASE_TIMEOUT", "60.0"))


@dataclass
class Lease:
    """One agent identity a parent owns, and whatever instance (if any) is currently live behind it."""
    agent_id: str
    agent_type: str
    owner: str
    state: str  # "active" | "warm" | "cold"
    instance: Agent | None = None
    context: dict = field(default_factory=dict)
    warm_timer: threading.Timer | None = None


class Coordinator:
    """
    Hands out agent leases, enforces each agent type's hard instance cap,
    and manages the active/warm/cold lifecycle of leased instances.
    """

    def __init__(self, bus, caps: dict[str, int], factories: dict[str, Callable[[], Agent]], on_event=None):
        self._bus = bus
        self._factories = factories
        self._caps = dict(caps)  # kept for snapshot()'s "active vs. cap" reporting
        # Optional live observer for a GUI's mesh-grid animation (mirrors
        # MeshBus's own on_event - see its docstring). route() is where this
        # belongs rather than MeshBus.send(): every message reaches route()
        # eventually (both the initial external hop AND every internal
        # call_agent() hop, which goes straight through the coordinator and
        # never passes back through send()), so this is the one place that
        # actually sees all of them.
        self._on_event = on_event

        # Hard cap per type, no pre-populated idle pool - an instance only
        # exists while it's actually doing something.
        self._semaphores = {t: threading.Semaphore(n) for t, n in caps.items()}
        self._queues = {t: queue.Queue() for t in caps}  # reserved for ordering/visibility
        self._waiting_counts = {t: 0 for t in caps}

        self._leases: dict[str, Lease] = {}
        self._cold_storage: dict[str, dict] = {}

        self._lock = threading.Lock()

    def _log(self, event: str):
        """Print a one-line event for the live mesh log (used by the demo's terminal dashboard)."""
        print(f"[mesh] {event}")

    def _emit(self, event_type: str, message):
        if self._on_event is None:
            return
        try:
            self._on_event({
                "type": event_type,  # "sent"
                "sender": message.sender,
                "recipient": message.recipient,
                "is_reply": message.is_reply,
                "timestamp": message.timestamp.isoformat(),
            })
        except Exception:
            pass  # a broken GUI observer must never take down message routing

    def request_lease(self, agent_type: str, owner: str, agent_id: str | None = None) -> str:
        """
        Get (or reuse) an agent_id of the given type for `owner`. Passing in
        a previously-returned agent_id this owner already holds reuses that
        identity (a follow-up on the same task) instead of spawning a new
        instance and consuming a fresh slot.
        """
        if agent_id is not None:
            with self._lock:
                lease = self._leases.get(agent_id)
            if lease is not None and lease.owner == owner:
                self._ensure_active(agent_id)
                return agent_id

        with self._lock:
            self._waiting_counts[agent_type] += 1
        acquired = self._semaphores[agent_type].acquire(timeout=LEASE_TIMEOUT)
        with self._lock:
            self._waiting_counts[agent_type] -= 1

        if not acquired:
            self._log(f"{owner} gave up waiting for a {agent_type} slot after {LEASE_TIMEOUT:.0f}s")
            raise TimeoutError(
                f"no {agent_type} slot available within {LEASE_TIMEOUT:.0f}s "
                f"(type is at its instance cap - possible stuck loop)"
            )

        instance = self._factories[agent_type]()
        instance.attach_mesh(self)
        new_agent_id = str(uuid.uuid4())
        instance.agent_id = new_agent_id
        instance.start()
        self._log(f"spawned a new {agent_type} instance for {owner} (lease {new_agent_id})")

        with self._lock:
            self._leases[new_agent_id] = Lease(
                agent_id=new_agent_id,
                agent_type=agent_type,
                owner=owner,
                state="active",
                instance=instance,
            )

        return new_agent_id

    def _ensure_active(self, agent_id: str) -> Agent:
        """
        Make sure the instance behind this agent_id is actually running,
        reloading it from cold storage (or waking it from the warm cache)
        if needed. Returns the live instance.
        """
        with self._lock:
            lease = self._leases[agent_id]
            state = lease.state

        if state == "active":
            return lease.instance

        if state == "warm":
            with self._lock:
                if lease.warm_timer is not None:
                    lease.warm_timer.cancel()
                    lease.warm_timer = None
                lease.state = "active"
            return lease.instance

        # state == "cold": reload - same blocking/queueing as a brand-new lease.
        # A real latency cost here is expected, not an error.
        self._semaphores[lease.agent_type].acquire()

        instance = self._factories[lease.agent_type]()
        instance.attach_mesh(self)
        instance.agent_id = agent_id

        with self._lock:
            context = self._cold_storage.pop(agent_id, {})
        instance.restore_context(context)
        instance.start()
        self._log(f"reloaded {lease.agent_type} ({agent_id}) from cold storage for {lease.owner}")

        with self._lock:
            lease.instance = instance
            lease.state = "active"

        return instance

    def route(self, message):
        """
        One routing surface for both directly-registered agents (looked up
        by name on the bus - bridges, which have no owner in the lease
        sense and are deliberately left unchecked) and leased identities
        (looked up by agent_id, which may need reloading from cold storage
        first).

        Gate-checked first, same as MeshBus.send() - this is the only place
        that sees every internal agent-to-agent hop (call_agent() routes
        straight through here, never back through send()), so this is where
        corruption spreading between agents actually gets a chance to be
        caught and strike whoever's relaying it, not just the outermost
        external hop. Reuses self._bus.gate (not a separate gate of its
        own) so the same Gate/QuarantineManager instance governs both the
        external and internal hops - one real, unified strike/quarantine
        state, independently toggleable from the document-ingestion gate by
        whatever constructs MeshBus. A blocked message that's part of a
        call_agent() exchange (its correlation_id is set - never true for an
        external bridge's request, which always leaves it None) gets an
        immediate synthetic "blocked" reply bounced back to whoever is
        actually waiting on it, via _bounce_blocked() below - otherwise the
        waiting agent would sit out its own call_agent() timeout (10-60s)
        for every single blocked hop in a chain, turning one blocked message
        into a multi-second hang (and a stress test's whole batch visibly
        stalling) instead of the corrupted chain failing fast.

        For a leased identity, a NEW request (not a reply) must come from
        whoever actually owns that lease - this is enforcement, not just
        convention: request_lease()/call_agent() are already safe by
        construction, but route() itself is reachable from any hand-built
        Message (e.g. a direct test path, or a future agent type), and
        nothing should be able to address a lease it doesn't own just by
        knowing/guessing its id. A reply is exempt: the ownership edge runs
        the other way for a reply (the callee is never the lease's owner),
        and reply authenticity is already enforced by deliver()'s own
        private correlation_id match - a sender check here would reject
        every legitimate reply.
        """
        # getattr, not a plain attribute access: route()'s own tests (and
        # other lightweight callers) pass a minimal bus-like stand-in that
        # has no .gate at all - that must mean "no gate", not an AttributeError.
        gate = getattr(self._bus, "gate", None) if self._bus is not None else None
        if gate is not None:
            original = message
            message = gate.process(message)
            if message is None:
                self._emit("blocked", original)
                if original.correlation_id is not None:
                    self._bounce_blocked(original)
                return

        if self._bus is not None and message.recipient in self._bus._agents:
            self._bus._agents[message.recipient].deliver(message)
            self._emit("sent", message)
            return

        with self._lock:
            lease = self._leases.get(message.recipient)

        if lease is not None:
            if not message.is_reply and message.sender != lease.owner:
                raise PermissionError(
                    f"{message.sender!r} does not own lease {message.recipient!r} "
                    f"(owned by {lease.owner!r})"
                )
            instance = self._ensure_active(message.recipient)
            instance.deliver(message)
            self._emit("sent", message)
            return

        if message.is_reply:
            # A reply with nowhere left to go (its recipient was released,
            # possibly mid-call - see the cascading release() docstring)
            # is the same kind of stale/late situation deliver() already
            # drops-and-logs rather than treating as an error.
            self._log(f"dropped a stale/late reply from {message.sender} (no such recipient)")
            return

        raise ValueError(f"route(): unknown recipient {message.recipient!r}")

    def _bounce_blocked(self, original):
        """
        A blocked message that was part of a call_agent() exchange (request
        or reply, both carry the same correlation_id) leaves someone
        sitting in reply_q.get(timeout=...) with nothing ever going to
        arrive. Deliver an immediate synthetic "blocked" reply to whoever is
        actually waiting on that correlation_id, so the chain fails fast.

        Only ever reachable for a message whose correlation_id is set - an
        external bridge's request always leaves it None (ClientBridgeAgent
        reads its own .inbox directly, not via this correlation matching),
        so `waiter` below is always a genuine leased agent_id, never a
        bridge name.
        """
        waiter = original.sender if not original.is_reply else original.recipient
        with self._lock:
            lease = self._leases.get(waiter)
        if lease is None or lease.instance is None:
            return  # waiter already released/cold - nothing left to bounce this to
        reply = Message(
            sender=original.recipient if not original.is_reply else original.sender,
            recipient=waiter,
            content="(blocked by the security gate)",
            correlation_id=original.correlation_id,
            is_reply=True,
        )
        lease.instance.deliver(reply)

    def on_work_done(self, agent_id: str, context: dict):
        """
        Called automatically after an instance replies with nothing further
        queued up. Keeps it alive (warm), holding its slot, for a short
        grace period instead of tearing it down right away, in case a
        follow-up arrives quickly.
        """
        with self._lock:
            lease = self._leases.get(agent_id)
            if lease is None:
                return  # already released (e.g. a one-shot caller) - nothing to do, race with release()
            lease.state = "warm"
            lease.context = context
            lease.warm_timer = threading.Timer(WARM_TTL, self._cold_store, args=[agent_id])
            lease.warm_timer.start()
        self._log(f"{lease.agent_type} ({agent_id}) idle, holding its slot for {WARM_TTL:.0f}s")

    def _cold_store(self, agent_id: str):
        """
        Timer callback: if the lease is still warm (no follow-up arrived in
        time), tear the instance down, move its context to cold storage,
        and release its slot so something else waiting can use it.
        """
        with self._lock:
            lease = self._leases.get(agent_id)
            if lease is None or lease.state != "warm":
                return  # already reactivated or released in the meantime - nothing to do
            instance = lease.instance
            agent_type = lease.agent_type
            self._cold_storage[agent_id] = lease.context
            lease.instance = None
            lease.state = "cold"
            lease.warm_timer = None

        instance.stop()
        self._semaphores[agent_type].release()
        self._log(f"{agent_type} ({agent_id}) went cold, slot released")

    def release(self, agent_id: str, owner: str):
        """
        Retire a lease for good - only the owning parent may do this. Tears
        down any live/warm instance, cancels any pending warm-cache timer,
        discards cold storage, forgets the lease entirely, and cascades:
        anything THIS agent itself owns (leases where .owner == agent_id -
        active, warm, or cold, found by the same scan either way since a
        cold lease's owner is never cleared) gets released too, recursively.
        So releasing the top of a call chain tears down everything it
        spawned along the way, not just itself.

        Known limitation, not fixed here (disproportionate scope for this
        project): if the instance behind agent_id is itself mid-call inside
        its OWN call_agent() wait (blocked on a nested reply, not on its
        own inbox), stop() can't actually interrupt that - there's no
        cooperative cancellation. The thread keeps running in the
        background, untracked, until its nested call resolves on its own;
        when it then tries to route its own reply, route() now drops it as
        stale instead of raising (see route()'s docstring) rather than
        crashing that orphaned thread.
        """
        self._release_one(agent_id, expected_owner=owner)

    def _release_one(self, agent_id: str, expected_owner: str | None):
        """
        One node of release()'s cascade. expected_owner=None skips the
        ownership check entirely - used only for recursive (child) calls,
        where the coordinator itself is driving the cascade and has already
        proven ownership transitively by finding child.owner == agent_id;
        it is never passed for the original, externally-requested release.
        """
        with self._lock:
            lease = self._leases.get(agent_id)
            if lease is None:
                return  # already released / never existed - nothing to do
            if expected_owner is not None and lease.owner != expected_owner:
                raise PermissionError(
                    f"{expected_owner!r} does not own lease {agent_id!r} (owned by {lease.owner!r})"
                )

            instance = lease.instance
            agent_type = lease.agent_type
            actual_owner = lease.owner
            was_holding_slot = lease.state in ("active", "warm")
            if lease.warm_timer is not None:
                lease.warm_timer.cancel()
            self._cold_storage.pop(agent_id, None)
            del self._leases[agent_id]
            # Snapshotted under the same lock as the delete above, so this
            # can't race with a child being added/removed mid-cascade.
            child_ids = [l.agent_id for l in self._leases.values() if l.owner == agent_id]

        # Deliberately outside the lock: stop()'s join(timeout=2) can block
        # for up to 2s, and recursing into children below means more lock
        # acquisitions - never want to hold self._lock across either, or
        # unrelated request_lease()/route() calls from other threads would
        # stall behind a single release() call.
        if instance is not None:
            instance.stop()
        if was_holding_slot:
            self._semaphores[agent_type].release()
        self._log(f"{agent_type} ({agent_id}) released by {actual_owner}, slot freed")

        for child_id in child_ids:
            self._release_one(child_id, expected_owner=None)

    def heartbeat_check(self, agent_id: str, timeout: float) -> bool:
        """
        Whether the agent behind this lease looks alive. Warm/cold states
        have no live instance to be "stalled" - reload latency is expected,
        not a liveness failure - so only an actively-running instance's own
        heartbeat is actually checked.
        """
        with self._lock:
            lease = self._leases.get(agent_id)
            if lease is None:
                return False
            if lease.state != "active":
                return True
            instance = lease.instance

        return instance.is_alive(timeout)

    def snapshot(self) -> dict:
        """
        Current mesh state for the GUI/admin view: per agent type, how many
        instances are active vs. the cap, how many are warm/cold, and how
        many requests are queued; plus every open lease.
        """
        with self._lock:
            by_type = {}
            for agent_type, cap in self._caps.items():
                leases_of_type = [l for l in self._leases.values() if l.agent_type == agent_type]
                by_type[agent_type] = {
                    "active": sum(1 for l in leases_of_type if l.state == "active"),
                    "cap": cap,
                    "warm": sum(1 for l in leases_of_type if l.state == "warm"),
                    "cold": sum(1 for l in leases_of_type if l.state == "cold"),
                    "queue_length": self._waiting_counts[agent_type],
                }

            leases = [
                {"agent_id": l.agent_id, "agent_type": l.agent_type, "owner": l.owner, "state": l.state}
                for l in self._leases.values()
            ]

        # TODO: merge in storage.log.DecisionLog.recent() once that lane lands
        return {"by_type": by_type, "leases": leases}

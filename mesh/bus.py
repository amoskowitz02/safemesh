# Lane: Mesh + Agents + RAG (Adam)
# Message passing between agents. Other lanes import from here.
# (send() calls the Gate - wired in by the Security lane for issues #5 and #14.)

from dataclasses import dataclass, field
from datetime import datetime


@dataclass
class Message:
    """One message sent from one agent to another."""
    sender: str
    recipient: str
    content: str
    timestamp: datetime = field(default_factory=datetime.now)
    correlation_id: str | None = None
    # correlation_id is overloaded: it addresses a specific leased instance
    # AND tags a message for reply-matching. is_reply disambiguates the two
    # - a request carries a correlation_id but is_reply=False; only an
    # actual reply sets it True, which is what a receiving agent's dispatch
    # loop uses to tell "new work addressed to my lease" apart from "a
    # reply I'm waiting on" (or no longer waiting on - see agents/base.py).
    is_reply: bool = False
    # TODO: add a taint label field once guardrails needs to mark untrusted content


class MeshBus:
    """Routes messages between registered agents."""

    def __init__(self, gate=None, coordinator=None, on_event=None):
        # gate comes first: the guardrails/red-team lane constructs this
        # positionally everywhere (MeshBus(gate), including real app code in
        # gui/redteam_panel.py, not just tests) - keep that call site working.
        # Adam's own run_mesh.py already passes coordinator by keyword, so
        # this order doesn't affect it.
        self._agents = {}  # agent name -> Agent instance
        self._coordinator = coordinator
        # Security lane (issues #5, #14): every message goes through the Gate first.
        # None = no checks (only for tests/demos of an unprotected mesh).
        self.gate = gate
        # Optional live observer for a GUI's mesh-grid animation (the one new
        # piece of plumbing Mesh_Simulation_Plan.md calls for) - called with a
        # small dict on every send(), sent or blocked. None = no observer,
        # zero overhead, same behavior as before this existed.
        self._on_event = on_event

    def register(self, agent):
        """Register a directly-addressed agent (looked up by name), as opposed to a leased identity."""
        self._agents[agent.name] = agent

    def _emit(self, event_type: str, message: "Message"):
        if self._on_event is None:
            return
        try:
            self._on_event({
                "type": event_type,  # "sent" | "blocked"
                "sender": message.sender,
                "recipient": message.recipient,
                "is_reply": message.is_reply,
                "timestamp": message.timestamp.isoformat(),
            })
        except Exception:
            pass  # a broken GUI observer must never take down message routing

    def send(self, message: Message) -> bool:
        """Deliver `message` to its recipient. Returns True if it was delivered.

        The Gate refuses quarantined senders, rate-limited senders and risky content
        (and logs every decision). When it masks a leaked secret, the redacted copy
        is what gets delivered - so this calls gate.process() (not gate.check()),
        since process() is what actually hands back the redacted message.
        """
        original = message
        if self.gate is not None:
            message = self.gate.process(message)  # None = blocked
            if message is None:
                self._emit("blocked", original)
                return False

        if self._coordinator is not None:
            # The coordinator's own route() emits the "sent" event for this -
            # it's the common path every message reaches (both this external
            # hop and every internal call_agent() hop, which routes directly
            # through the coordinator and never comes back through send()).
            # Emitting it here too would double-fire for this one hop.
            self._coordinator.route(message)
        else:
            recipient = self._agents.get(message.recipient)
            if recipient is None:
                return False
            # deliver(), not receive(): the thread-safe entry point every
            # other delivery path in the mesh uses (see mesh/coordinator.py's
            # own route()) - receive() is the per-agent handler only called
            # from an agent's own dispatch thread.
            recipient.deliver(message)
            self._emit("sent", message)

        return True

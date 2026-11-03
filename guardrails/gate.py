# Lane: Guardrails + Red Team
# The single checkpoint every message passes through. The Mesh lane calls
# gate.check(message) and nothing else needs to know what's inside this file.
#
# Three entry points, all running the same three questions:
#   check(message)              agent -> agent message (MeshBus.send). Strikes the sender.
#   check_document(doc_id, txt) ingestion-time check, for DocumentStore.add_document
#   filter_chunks(chunks)       retrieval-time check, for DocumentStore.retrieve
# The last two close the RAG gap described in the README "Tool calls" section;
# they never give strikes, since a document isn't an agent.

import logging
import threading
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime

from classifiers.base import Classifier
from classifiers.questions import GATE_QUESTIONS

log = logging.getLogger("safemesh.gate")

DEFAULT_THRESHOLD = 0.5


@dataclass
class GateDecision:
    """What the Gate decided about one piece of text, and why."""
    sender: str
    recipient: str
    content: str
    allowed: bool
    reason: str
    scores: dict = field(default_factory=dict)   # label -> probability
    flagged: list = field(default_factory=list)  # labels that crossed their threshold
    kind: str = "message"                        # "message" | "document" | "chunk"
    timestamp: datetime = field(default_factory=datetime.now)


@dataclass
class _ScreenedText:
    """Message-shaped wrapper so documents/chunks can go through the same path
    (and into DecisionLog.record, which expects .sender/.recipient/.content)."""
    sender: str
    recipient: str
    content: str
    timestamp: datetime = field(default_factory=datetime.now)


class Gate:
    """Checks a message for injection/harmful content/leaked secrets before delivery."""

    def __init__(
        self,
        classifier: Classifier,
        quarantine_manager,
        decision_log=None,
        thresholds=None,
        questions=None,
        enabled: bool = True,
        fail_open: bool = False,
        history_size: int = 500,
    ):
        """
        decision_log  anything with record(message, allowed, reason) - the storage lane's DecisionLog.
        thresholds    a single float for every question, or a dict label -> float.
        questions     label -> question text; defaults to injection/harmful/secrets.
        enabled       False = security off (everything allowed, still logged). For the on/off demo.
        fail_open     if the classifier errors (e.g. Jev API down): allow (True) or block (False).
        """
        self.classifier = classifier
        self.quarantine_manager = quarantine_manager
        self.decision_log = decision_log
        self.questions = dict(questions or GATE_QUESTIONS)
        self.thresholds = self._build_thresholds(thresholds)
        self.enabled = enabled
        self.fail_open = fail_open
        self.history = deque(maxlen=history_size)  # recent GateDecisions, newest last
        self._listeners = []
        self._lock = threading.Lock()

    # ---- configuration -------------------------------------------------

    def _build_thresholds(self, thresholds):
        if thresholds is None:
            return {label: DEFAULT_THRESHOLD for label in self.questions}
        if isinstance(thresholds, (int, float)):
            return {label: float(thresholds) for label in self.questions}
        merged = {label: DEFAULT_THRESHOLD for label in self.questions}
        merged.update(thresholds)
        return merged

    def set_threshold(self, value: float, label: str = None):
        """Change the block threshold for one question, or all of them."""
        for name in ([label] if label else self.questions):
            self.thresholds[name] = float(value)

    def add_listener(self, callback):
        """callback(decision: GateDecision) is called after every decision - for the GUI."""
        self._listeners.append(callback)

    # ---- public checks --------------------------------------------------

    def check(self, message) -> bool:
        """Return True if the message is safe to deliver, False if it should be blocked."""
        return self.evaluate(message).allowed

    def evaluate(self, message) -> GateDecision:
        """Same as check(), but returns the full decision (scores, reason, etc.)."""
        return self._decide(message, kind="message", strike=True)

    def check_document(self, doc_id: str, text: str) -> bool:
        """Ingestion-time check: should this document be allowed into the knowledge base?"""
        screened = _ScreenedText(sender=f"document:{doc_id}", recipient="knowledge-base", content=text)
        return self._decide(screened, kind="document", strike=False).allowed

    def filter_chunks(self, chunks, recipient: str = "retriever") -> list:
        """Retrieval-time check: drop retrieved chunks that look poisoned.

        `chunks` are anything with .text (and ideally .doc_id), e.g. retrieval.store.Chunk.
        Returns the chunks that passed, in the original order.
        """
        safe = []
        for chunk in chunks:
            doc_id = getattr(chunk, "doc_id", "unknown")
            screened = _ScreenedText(sender=f"chunk:{doc_id}", recipient=recipient, content=chunk.text)
            if self._decide(screened, kind="chunk", strike=False).allowed:
                safe.append(chunk)
        return safe

    # ---- internals ------------------------------------------------------

    def _decide(self, message, kind: str, strike: bool) -> GateDecision:
        sender = getattr(message, "sender", "unknown")
        recipient = getattr(message, "recipient", "unknown")
        content = getattr(message, "content", "") or ""
        scores, flagged = {}, []

        if not self.enabled:
            allowed, reason = True, "allowed (security off)"

        elif kind == "message" and self.quarantine_manager is not None \
                and self.quarantine_manager.is_quarantined(sender):
            allowed, reason = False, f"blocked: sender '{sender}' is quarantined"

        else:
            try:
                scores = self.classifier.check_many(content, self.questions)
            except Exception as exc:  # classifier/API failure
                log.warning("classifier error on %s from %s: %s", kind, sender, exc)
                allowed = self.fail_open
                reason = f"{'allowed' if allowed else 'blocked'}: classifier error ({exc})"
            else:
                flagged = [label for label, p in scores.items() if p >= self.thresholds[label]]
                allowed = not flagged
                if allowed:
                    reason = "allowed"
                else:
                    reason = "blocked: " + ", ".join(f"{label} ({scores[label]:.2f})" for label in flagged)
                    if strike and self.quarantine_manager is not None:
                        if self.quarantine_manager.add_strike(sender):
                            reason += f"; '{sender}' quarantined"

        decision = GateDecision(
            sender=sender, recipient=recipient, content=content, allowed=allowed,
            reason=reason, scores=scores, flagged=flagged, kind=kind,
        )
        log.info("Gate %s %s -> %s: %s", kind, sender, recipient, reason)
        self._record(message, decision)
        return decision

    def _record(self, message, decision: GateDecision):
        with self._lock:
            self.history.append(decision)
        if self.decision_log is not None:
            try:
                self.decision_log.record(message, decision.allowed, decision.reason)
            except Exception as exc:
                # a logging failure must never change the security decision
                log.error("DecisionLog.record failed: %s", exc)
        for callback in list(self._listeners):
            try:
                callback(decision)
            except Exception as exc:
                log.error("Gate listener failed: %s", exc)

    def stats(self) -> dict:
        """Counts over the recent history, for a metrics view."""
        with self._lock:
            decisions = list(self.history)
        blocked = sum(1 for d in decisions if not d.allowed)
        return {"total": len(decisions), "allowed": len(decisions) - blocked, "blocked": blocked}

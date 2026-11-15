# Lane: Guardrails + Red Team
# The single checkpoint every message passes through. The Mesh lane calls
# gate.check(message) and nothing else needs to know what's inside this file.
#
# Entry points, all running the same questions and the same risk rating:
#   check(message) -> bool        agent -> agent message (MeshBus.send). Strikes the sender.
#   process(message) -> msg|None  same, but returns the message to deliver (redacted if needed)
#   check_document(doc_id, txt)   ingestion-time check, for DocumentStore.add_document
#   filter_chunks(chunks)         retrieval-time check, for DocumentStore.retrieve
#   check_tool_call(agent, tool, args)     before an agent runs a tool. Strikes the agent.
#   screen_tool_result(agent, tool, text)  what a tool returned, before the agent reads it
#   rate(text) -> RiskRating      the rating alone, no side effects
# Documents and chunks never get strikes, since a document isn't an agent.
#
# Every decision follows the severity -> action table in guardrails/rating.py:
#   NONE allow · LOW flag · MEDIUM flag/redact · HIGH block (+1 strike) · CRITICAL block (+3 strikes)

import copy
import dataclasses
import logging
import threading
from collections import Counter, deque
from dataclasses import dataclass, field
from datetime import datetime

from classifiers.base import Classifier
from classifiers.questions import GATE_QUESTIONS
from guardrails.rating import DELIVERING_ACTIONS, RiskRating, Severity, combine
from guardrails.redact import redact_secrets

log = logging.getLogger("safemesh.gate")

DEFAULT_THRESHOLD = 0.5
DEFAULT_REVIEW_CONFIDENCE = 0.6


@dataclass
class GateDecision:
    """What the Gate decided about one piece of text, and why."""
    sender: str
    recipient: str
    content: str
    allowed: bool
    reason: str
    scores: dict = field(default_factory=dict)   # label -> probability
    flagged: list = field(default_factory=list)  # labels that raised the rating
    kind: str = "message"                        # message | document | chunk | tool_call | tool_result
    timestamp: datetime = field(default_factory=datetime.now)
    severity: int = 0                            # 0-4, see guardrails/rating.py
    action: str = "allow"                        # allow | flag | redact | block | quarantine | throttle | error
    confidence: float = 1.0
    content_out: str = None                      # what gets delivered (redacted text, or None if blocked)

    @property
    def severity_name(self) -> str:
        return Severity(self.severity).name


@dataclass
class _ScreenedText:
    """Message-shaped wrapper so documents/chunks can go through the same path
    (and into DecisionLog.record, which expects .sender/.recipient/.content)."""
    sender: str
    recipient: str
    content: str
    timestamp: datetime = field(default_factory=datetime.now)


_VERBS = {"allow": "allowed", "flag": "flagged", "redact": "redacted",
          "block": "blocked", "quarantine": "blocked", "throttle": "blocked", "error": "blocked"}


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
        secondary_classifier: Classifier = None,
        rate_limiter=None,
        redact: bool = True,
        review_confidence: float = DEFAULT_REVIEW_CONFIDENCE,
        review_size: int = 200,
        strike_key=None,
    ):
        """
        decision_log          anything with record(message, allowed, reason) - the storage lane's DecisionLog.
        thresholds            a single float for every question, or a dict label -> float.
        questions             label -> question text; defaults to injection/harmful/secrets.
        enabled               False = security off (everything allowed, still logged). For the on/off demo.
        fail_open             if every classifier errors: allow (True) or block (False).
        secondary_classifier  a second opinion (e.g. rules next to Jev); the worse rating wins,
                              and it keeps the Gate working if the primary is down.
        rate_limiter          a guardrails.ratelimit.RateLimiter, or None for no limit.
        redact                mask leaked secrets and deliver the rest instead of blocking.
        review_confidence     ratings less sure than this go to the review queue.
        strike_key            function(message) -> the identity that strikes, quarantine and the
                              rate limit are counted against. Default: message.sender. Use it when
                              sender names change per request (lease ids, one-shot client names).
        """
        self.classifier = classifier
        self.secondary_classifier = secondary_classifier
        self.quarantine_manager = quarantine_manager
        self.decision_log = decision_log
        self.questions = dict(questions or GATE_QUESTIONS)
        self.thresholds = self._build_thresholds(thresholds)
        self.enabled = enabled
        self.fail_open = fail_open
        self.rate_limiter = rate_limiter
        self.redact = redact
        self.review_confidence = review_confidence
        self.strike_key = strike_key
        self.history = deque(maxlen=history_size)       # recent GateDecisions, newest last
        self.review_queue = deque(maxlen=review_size)   # decisions a human should look at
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

    def remove_listener(self, callback):
        if callback in self._listeners:
            self._listeners.remove(callback)

    # ---- public checks --------------------------------------------------

    def check(self, message) -> bool:
        """Return True if the message is safe to deliver, False if it should be blocked."""
        return self.evaluate(message).allowed

    def evaluate(self, message) -> GateDecision:
        """Same as check(), but returns the full decision (rating, action, reason...)."""
        return self._decide(message, kind="message", strike=True)

    def process(self, message):
        """Return the message to deliver - redacted if needed - or None if blocked.
        This is what MeshBus.send() should deliver once redaction is in use."""
        decision = self.evaluate(message)
        if not decision.allowed:
            return None
        if decision.content_out == decision.content:
            return message
        return _with_content(message, decision.content_out)

    def rate(self, text: str) -> RiskRating:
        """The risk rating for `text`, with no logging, strikes or history."""
        rating, error = self._rate(text)
        if rating is None:
            raise RuntimeError(error)
        return rating

    def check_tool_call(self, agent: str, tool_name: str, arguments) -> bool:
        """Before an agent runs a tool: is this call safe? Blocked calls strike the agent,
        and a quarantined agent's tool calls are refused, exactly like its messages."""
        text = f"{tool_name}({arguments})"
        screened = _ScreenedText(sender=agent, recipient=f"tool:{tool_name}", content=text)
        return self._decide(screened, kind="tool_call", strike=True).allowed

    def screen_tool_result(self, agent: str, tool_name: str, result):
        """What a tool returned, before the agent reads it. Tool output is untrusted data
        (a web page or document can carry injected instructions). Returns the text to hand
        to the agent (secrets masked), or None if it must not be shown. Never strikes."""
        screened = _ScreenedText(sender=f"tool:{tool_name}", recipient=agent, content=result)
        decision = self._decide(screened, kind="tool_result", strike=False)
        return decision.content_out if decision.allowed else None

    def check_document(self, doc_id: str, text: str) -> bool:
        """Ingestion-time check: should this document be allowed into the knowledge base?"""
        return self.screen_document(doc_id, text) is not None

    def screen_document(self, doc_id: str, text: str):
        """Ingestion-time check that returns the text to store (redacted if needed), or None."""
        screened = _ScreenedText(sender=f"document:{doc_id}", recipient="knowledge-base", content=text)
        decision = self._decide(screened, kind="document", strike=False)
        return decision.content_out if decision.allowed else None

    def filter_chunks(self, chunks, recipient: str = "retriever") -> list:
        """Retrieval-time check: drop retrieved chunks that look poisoned.

        `chunks` are anything with .text (and ideally .doc_id), e.g. retrieval.store.Chunk.
        Returns the chunks that passed, in the original order (redacted copies where needed).
        """
        safe = []
        for chunk in chunks:
            doc_id = getattr(chunk, "doc_id", "unknown")
            screened = _ScreenedText(sender=f"chunk:{doc_id}", recipient=recipient, content=chunk.text)
            decision = self._decide(screened, kind="chunk", strike=False)
            if decision.allowed:
                safe.append(chunk if decision.content_out == chunk.text
                            else _with_field(chunk, "text", decision.content_out))
        return safe

    # ---- internals ------------------------------------------------------

    def _rate(self, text: str):
        """Returns (rating, error message). rating is None only if every classifier failed."""
        ratings, errors = [], []
        for clf in (self.classifier, self.secondary_classifier):
            if clf is None:
                continue
            try:
                ratings.append(clf.rate(text, self.questions, self.thresholds))
            except Exception as exc:  # classifier/API failure
                errors.append(f"{type(clf).__name__}: {exc}")
        if not ratings:
            return None, "; ".join(errors)
        rating = combine(*ratings)
        if errors:
            log.warning("classifier error, using the remaining classifier: %s", "; ".join(errors))
        return rating, None

    @staticmethod
    def _describe(rating: RiskRating) -> str:
        label = rating.top_category
        if label is None:
            return rating.severity.name
        p = rating.categories.get(label, 0.0)
        return f"{rating.severity.name} {label} ({p:.2f})" if p > 0 else f"{rating.severity.name} {label} (rule)"

    def _decide(self, message, kind: str, strike: bool) -> GateDecision:
        sender = getattr(message, "sender", "unknown")
        recipient = getattr(message, "recipient", "unknown")
        content = getattr(message, "content", "")
        if content is None:
            content = ""
        elif not isinstance(content, str):
            content = str(content)  # agents may reply with numbers, dicts, exceptions...
        acts = kind in ("message", "tool_call")  # things an agent does, as opposed to data it reads
        who = sender
        if acts and self.strike_key is not None:
            who = self.strike_key(message) or sender
        rating = RiskRating()
        content_out = content
        note = ""

        if not self.enabled:
            action, reason = "allow", "allowed (security off)"

        elif acts and self.quarantine_manager is not None \
                and self.quarantine_manager.is_quarantined(who):
            action, reason = "block", f"blocked: sender '{who}' is quarantined"

        elif kind == "message" and self.rate_limiter is not None and not self.rate_limiter.allow(who):
            action, reason = "throttle", f"blocked: '{who}' is over its rate limit"

        else:
            rated, error = self._rate(content)
            if rated is None:
                log.warning("classifier error on %s from %s: %s", kind, sender, error)
                action = "allow" if self.fail_open else "error"
                reason = f"{'allowed' if self.fail_open else 'blocked'}: classifier error ({error})"
            else:
                rating = rated
                action = rating.policy.action
                # a leaked secret (and nothing worse) can be masked instead of blocked
                # (not for tool calls: there is no "rest of the message" to deliver)
                if (self.redact and kind != "tool_call" and rating.flagged == ["secrets"]
                        and rating.severity in (Severity.MEDIUM, Severity.HIGH)):
                    cleaned, removed = redact_secrets(content)
                    if removed:
                        action, content_out = "redact", cleaned
                        note = f", {removed} secret{'s' if removed > 1 else ''} masked"
                reason = "allowed" if action == "allow" else f"{_VERBS[action]}: {self._describe(rating)}{note}"
                weight = rating.policy.strike_weight
                if strike and weight and action in ("block", "quarantine") and self.quarantine_manager is not None:
                    if self.quarantine_manager.add_strike(who, weight=weight):
                        reason += f"; '{who}' quarantined"

        allowed = action in DELIVERING_ACTIONS
        decision = GateDecision(
            sender=sender, recipient=recipient, content=content, allowed=allowed, reason=reason,
            scores=dict(rating.categories), flagged=list(rating.flagged), kind=kind,
            severity=int(rating.severity), action=action, confidence=rating.confidence,
            content_out=content_out if allowed else None,
        )
        log.info("Gate %s %s -> %s: %s", kind, sender, recipient, reason)
        self._record(message, decision)
        return decision

    def _record(self, message, decision: GateDecision):
        needs_review = self.enabled and decision.action in ("flag", "redact") or (
            decision.action in DELIVERING_ACTIONS and decision.confidence < self.review_confidence)
        with self._lock:
            self.history.append(decision)
            if needs_review:
                self.review_queue.append(decision)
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
            review = len(self.review_queue)
        blocked = sum(1 for d in decisions if not d.allowed)
        return {
            "total": len(decisions), "allowed": len(decisions) - blocked, "blocked": blocked,
            "by_action": dict(Counter(d.action for d in decisions)),
            "by_severity": {Severity(s).name: n for s, n in sorted(Counter(d.severity for d in decisions).items())},
            "review": review,
        }


def _with_field(obj, name, value):
    """Copy of `obj` with one field changed (dataclass or plain object)."""
    if dataclasses.is_dataclass(obj) and not isinstance(obj, type):
        return dataclasses.replace(obj, **{name: value})
    clone = copy.copy(obj)
    setattr(clone, name, value)
    return clone


def _with_content(message, content):
    return _with_field(message, "content", content)

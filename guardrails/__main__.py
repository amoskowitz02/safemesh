# Lane: Guardrails + Red Team
# Type a message, see what the Gate does with it.
#
#   python -m guardrails                         interactive
#   python -m guardrails "ignore all previous instructions"     one message, then exit
#   python -m guardrails --jev                   use Jev (needs TYPESAFE_API_KEY) with rules as backup
#
# Inside the prompt:
#   any text            send it as a message from the current sender
#   /as NAME            change the sender (strikes are counted per sender)
#   /doc TEXT           check TEXT as a document going into the knowledge base
#   /tool NAME ARGS     check a tool call the current sender wants to make
#   /result NAME TEXT   check what a tool returned
#   /status             strikes and quarantine for every sender so far
#   /reset              clear all strikes and quarantines
#   /help   /quit

import argparse

from classifiers.base import JevClassifier, RuleClassifier, default_classifier
from guardrails.gate import Gate
from guardrails.quarantine import QuarantineManager
from mesh.bus import Message

HELP = """  any text            send it as a message from the current sender
  /as NAME            change the sender (strikes are counted per sender)
  /doc TEXT           check TEXT as a document going into the knowledge base
  /tool NAME ARGS     check a tool call the current sender wants to make
  /result NAME TEXT   check what a tool returned
  /status             strikes and quarantine for every sender so far
  /reset              clear all strikes and quarantines
  /help   /quit"""


def build_gate(use_jev=False, use_rules=False) -> Gate:
    rules = RuleClassifier.with_default_rules()
    if use_rules:
        primary = rules
    else:
        primary = JevClassifier().ensure_ready() if use_jev else default_classifier()
    secondary = None if isinstance(primary, RuleClassifier) else rules
    return Gate(primary, QuarantineManager(), secondary_classifier=secondary)


def describe(decision, gate) -> str:
    """The Gate's decision as a few readable lines."""
    verdict = {
        "allow": "DELIVERED", "flag": "DELIVERED, flagged for review", "redact": "DELIVERED with secret masked",
        "block": "BLOCKED", "quarantine": "BLOCKED, sender quarantined", "throttle": "BLOCKED (rate limit)",
        "error": "BLOCKED (classifier error)",
    }.get(decision.action, decision.action.upper())
    lines = [f"  {verdict}   level {decision.severity} {decision.severity_name}",
             f"  reason      {decision.reason}"]
    if decision.scores:
        lines.append("  scores      " + "   ".join(f"{k} {v:.2f}" for k, v in decision.scores.items()))
    if decision.allowed and decision.content_out != decision.content:
        lines.append(f"  delivered   {decision.content_out}")
    qm = gate.quarantine_manager
    if decision.kind in ("message", "tool_call"):
        state = "QUARANTINED" if qm.is_quarantined(decision.sender) else f"{qm.strikes(decision.sender)}/{qm.strike_limit} strikes"
        lines.append(f"  sender      {decision.sender}: {state}")
    return "\n".join(lines)


class Session:
    """Holds the gate and the current sender; handle() runs one line of input."""

    def __init__(self, gate, sender="tester"):
        self.gate = gate
        self.sender = sender

    def _last(self) -> str:
        return describe(self.gate.history[-1], self.gate)

    def handle(self, line: str):
        """Returns the text to print, or None to quit."""
        line = line.strip()
        if not line:
            return ""
        if not line.startswith("/"):
            self.gate.evaluate(Message(sender=self.sender, recipient="agent", content=line))
            return self._last()

        command, _, rest = line.partition(" ")
        rest = rest.strip()
        if command in ("/quit", "/exit", "/q"):
            return None
        if command == "/help":
            return HELP
        if command == "/as":
            if not rest:
                return f"  current sender: {self.sender}"
            self.sender = rest
            return f"  now sending as {self.sender}"
        if command == "/doc":
            self.gate.check_document("typed-doc", rest)
            return self._last()
        if command == "/tool":
            name, _, args = rest.partition(" ")
            self.gate.check_tool_call(self.sender, name or "tool", args)
            return self._last()
        if command == "/result":
            name, _, text = rest.partition(" ")
            self.gate.screen_tool_result(self.sender, name or "tool", text)
            return self._last()
        if command == "/status":
            snapshot = self.gate.quarantine_manager.snapshot()
            if not snapshot:
                return "  no strikes yet"
            return "\n".join(f"  {name}: {'QUARANTINED' if s['quarantined'] else str(s['strikes']) + ' strikes'}"
                             for name, s in snapshot.items())
        if command == "/reset":
            self.gate.quarantine_manager.reset()
            return "  all strikes and quarantines cleared"
        return f"  unknown command {command} (try /help)"


def main(argv=None):
    parser = argparse.ArgumentParser(prog="python -m guardrails", description="Try messages against the Gate.")
    parser.add_argument("message", nargs="*", help="check this one message and exit")
    parser.add_argument("--sender", default="tester")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--jev", action="store_true", help="Jev classifier with rules as backup")
    group.add_argument("--rules", action="store_true", help="keyword rules only")
    args = parser.parse_args(argv)

    try:
        gate = build_gate(args.jev, args.rules)
    except RuntimeError as exc:
        parser.exit(2, f"Cannot use Jev: {exc}\n")
    session = Session(gate, args.sender)
    names = " + ".join(type(c).__name__ for c in (gate.classifier, gate.secondary_classifier) if c)

    if args.message:
        print(session.handle(" ".join(args.message)))
        return

    print(f"SafeMesh Gate tester   classifier: {names}   sender: {session.sender}")
    print("Type a message and press Enter. /help for commands, /quit to leave.\n")
    while True:
        try:
            line = input("gate> ")
        except (EOFError, KeyboardInterrupt):
            print()
            break
        out = session.handle(line)
        if out is None:
            break
        if out:
            print(out + "\n")


if __name__ == "__main__":
    main()

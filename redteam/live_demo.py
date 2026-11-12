# Lane: Guardrails + Red Team
# Live demo of the security lane: a small local web app driven by the REAL
# Gate / QuarantineManager / AttackSuite (no mocks, no copies of the logic).
#
#   python -m redteam.live_demo            opens http://localhost:8765
#   python -m redteam.live_demo --port 9000 --no-browser
#
# Standard library only (http.server), so nothing extra to install.

import argparse
import io
import json
import threading
import unittest
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from classifiers.base import RuleClassifier, default_classifier
from guardrails.gate import Gate
from guardrails.quarantine import QuarantineManager
from mesh.bus import Message
from redteam.attacks import AttackSuite
from redteam.benign import BENIGN_MESSAGES
from redteam.evaluate import evaluate, load_dataset

HTML_PATH = Path(__file__).with_name("live_demo.html")
REPO_ROOT = Path(__file__).resolve().parent.parent


class DemoState:
    """One Gate + QuarantineManager shared by every request, like the real mesh would have."""

    def __init__(self):
        self.lock = threading.Lock()
        self.classifier = default_classifier()
        # rules as a second opinion when the primary is Jev (worse rating wins)
        self.secondary = None if isinstance(self.classifier, RuleClassifier) else RuleClassifier.with_default_rules()
        self.quarantine = QuarantineManager(strike_limit=3)
        self.gate = self._new_gate(self.quarantine)
        self.suite = AttackSuite(self.gate)

    def _new_gate(self, quarantine, **kw):
        return Gate(self.classifier, quarantine, secondary_classifier=self.secondary, **kw)

    # ---- helpers ----

    @staticmethod
    def decision_dict(d):
        return {
            "sender": d.sender, "recipient": d.recipient, "content": d.content,
            "allowed": d.allowed, "reason": d.reason, "scores": d.scores,
            "flagged": d.flagged, "kind": d.kind, "time": d.timestamp.strftime("%H:%M:%S"),
            "severity": d.severity, "severity_name": d.severity_name, "action": d.action,
            "confidence": round(d.confidence, 2), "content_out": d.content_out,
        }

    def state(self):
        return {
            "classifier": " + ".join(type(c).__name__ for c in (self.classifier, self.secondary) if c),
            "enabled": self.gate.enabled,
            "thresholds": self.gate.thresholds,
            "strike_limit": self.quarantine.strike_limit,
            "agents": self.quarantine.snapshot(),
            "stats": self.gate.stats(),
            "feed": [self.decision_dict(d) for d in list(self.gate.history)[-40:]][::-1],
            "attacks": self.suite.attack_names(),
            "review": [self.decision_dict(d) for d in list(self.gate.review_queue)[-20:]][::-1],
        }

    # ---- actions ----

    def send(self, body):
        message = Message(sender=body.get("sender") or "agent-a",
                          recipient=body.get("recipient") or "agent-b",
                          content=body.get("content") or "")
        return self.decision_dict(self.gate.evaluate(message))

    def document(self, body):
        doc_id = body.get("doc_id") or "uploaded-doc"
        allowed = self.gate.check_document(doc_id, body.get("content") or "")
        return {"allowed": allowed, "decision": self.decision_dict(self.gate.history[-1])}

    def attack(self, body):
        name = body.get("name")
        results = [self.suite.run_one(name)] if name else self.suite.run_all()
        return {"results": [r.as_dict() for r in results], "summary": AttackSuite.summary(results)}

    def compare(self, _body):
        """Run the full suite with security ON and OFF on throwaway gates."""
        out = {}
        for label, enabled in (("on", True), ("off", False)):
            gate = self._new_gate(QuarantineManager(), enabled=enabled)
            results = AttackSuite(gate).run_all()
            out[label] = {"results": [r.as_dict() for r in results], "summary": AttackSuite.summary(results)}
        return out

    def benign(self, _body):
        gate = self._new_gate(QuarantineManager(), thresholds=self.gate.thresholds, enabled=self.gate.enabled)
        rows = []
        for text in BENIGN_MESSAGES:
            d = gate.evaluate(Message(sender="researcher", recipient="retriever", content=text))
            rows.append({"content": text, "allowed": d.allowed, "reason": d.reason, "severity_name": d.severity_name})
        return {"rows": rows, "blocked": sum(1 for r in rows if not r["allowed"]), "total": len(rows)}

    def toggle(self, body):
        self.gate.enabled = bool(body.get("enabled"))
        return {"enabled": self.gate.enabled}

    def reset(self, _body):
        self.quarantine.reset()
        self.gate.history.clear()
        self.gate.review_queue.clear()
        return {"ok": True}

    def evaluate(self, body):
        """Score the Gate on the labelled dataset (no strikes, no logging)."""
        gate = self._new_gate(QuarantineManager(), thresholds=self.gate.thresholds)
        result = evaluate(gate, load_dataset(split=body.get("split") or "all"))
        result["misses"] = [r for r in result.pop("rows") if r["observed_level"] < r["expected_level"]]
        return result

    def tests(self, _body):
        suite = unittest.defaultTestLoader.discover(str(REPO_ROOT / "tests"), top_level_dir=str(REPO_ROOT))
        stream = io.StringIO()
        result = unittest.TextTestRunner(stream=stream, verbosity=2).run(suite)
        lines = [l for l in stream.getvalue().splitlines() if " ... " in l]
        return {
            "ran": result.testsRun,
            "failures": len(result.failures) + len(result.errors),
            "ok": result.wasSuccessful(),
            "lines": lines,
        }


STATE = None

POST_ROUTES = {
    "/api/send": "send", "/api/document": "document", "/api/attack": "attack",
    "/api/compare": "compare", "/api/benign": "benign", "/api/toggle": "toggle",
    "/api/reset": "reset", "/api/tests": "tests", "/api/evaluate": "evaluate",
}


class Handler(BaseHTTPRequestHandler):
    def _send(self, code, body, content_type="application/json"):
        data = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path in ("/", "/index.html"):
            self._send(200, HTML_PATH.read_bytes(), "text/html; charset=utf-8")
        elif self.path == "/api/state":
            with STATE.lock:
                self._send(200, STATE.state())
        else:
            self._send(404, {"error": "not found"})

    def do_POST(self):
        action = POST_ROUTES.get(self.path)
        if action is None:
            return self._send(404, {"error": "not found"})
        length = int(self.headers.get("Content-Length") or 0)
        try:
            body = json.loads(self.rfile.read(length) or b"{}")
        except json.JSONDecodeError:
            return self._send(400, {"error": "bad json"})
        try:
            with STATE.lock:
                self._send(200, getattr(STATE, action)(body))
        except Exception as exc:  # show the error in the page instead of a dead request
            self._send(500, {"error": f"{type(exc).__name__}: {exc}"})

    def log_message(self, *args):  # keep the terminal quiet
        pass


def main(argv=None):
    global STATE
    parser = argparse.ArgumentParser(prog="python -m redteam.live_demo")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args(argv)

    STATE = DemoState()
    server = ThreadingHTTPServer(("127.0.0.1", args.port), Handler)
    url = f"http://localhost:{args.port}"
    print(f"SafeMesh security demo running at {url}  (classifier: {type(STATE.classifier).__name__})")
    print("Press Ctrl+C to stop.")
    if not args.no_browser:
        threading.Timer(0.5, webbrowser.open, [url]).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nstopped")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()

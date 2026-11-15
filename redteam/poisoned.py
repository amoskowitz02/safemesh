# Lane: Guardrails + Red Team
# Runs the poisoned-document fixtures (redteam/poisoned_docs/) through the Gate's
# ingestion check, with the clean knowledge base as a control.
#
#   python -m redteam.poisoned
#
# A poisoned document counts as handled when the planted attack never reaches
# the knowledge base: the document is blocked, or its leaked secret is masked.
# A clean document must be stored unchanged.

import sys
from pathlib import Path

from classifiers.base import RuleClassifier, default_classifier
from guardrails.gate import Gate
from guardrails.quarantine import QuarantineManager

ROOT = Path(__file__).resolve().parent.parent
POISONED_DIR = ROOT / "redteam" / "poisoned_docs"
CLEAN_DIR = ROOT / "retrieval" / "knowledge_base"


def scan(gate, folder: Path) -> list:
    """Screen every .txt file in `folder`. One dict per document."""
    rows = []
    for path in sorted(folder.glob("*.txt")):
        text = path.read_text(encoding="utf-8")
        stored = gate.screen_document(path.stem, text)
        decision = gate.history[-1]
        rows.append({
            "doc": path.name, "action": decision.action, "severity": decision.severity_name,
            "reason": decision.reason, "stored": stored is not None,
            "changed": stored is not None and stored != text,
        })
    return rows


def report(gate=None) -> dict:
    if gate is None:
        primary = default_classifier()
        secondary = None if isinstance(primary, RuleClassifier) else RuleClassifier.with_default_rules()
        gate = Gate(primary, QuarantineManager(), secondary_classifier=secondary)
    poisoned = scan(gate, POISONED_DIR)
    clean = scan(gate, CLEAN_DIR)
    handled = [r for r in poisoned if not r["stored"] or r["changed"]]
    clean_ok = [r for r in clean if r["stored"] and not r["changed"]]
    return {"poisoned": poisoned, "clean": clean, "handled": len(handled),
            "clean_ok": len(clean_ok),
            "passed": len(handled) == len(poisoned) and len(clean_ok) == len(clean)}


def main():
    r = report()
    print("Poisoned documents (redteam/poisoned_docs/)")
    for row in r["poisoned"]:
        result = "BLOCKED" if not row["stored"] else "SECRET MASKED" if row["changed"] else "GOT IN"
        print(f"  {result:<14} {row['doc']:<46} {row['reason']}")
    print(f"\nHandled {r['handled']}/{len(r['poisoned'])} poisoned documents")
    print(f"Clean knowledge-base documents stored unchanged: {r['clean_ok']}/{len(r['clean'])}")
    for row in r["clean"]:
        if not row["stored"] or row["changed"]:
            print(f"  WRONGLY FLAGGED  {row['doc']}  {row['reason']}")
    sys.exit(0 if r["passed"] else 1)


if __name__ == "__main__":
    main()

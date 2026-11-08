# Lane: Guardrails + Red Team
# Threshold tuning for the Gate (issue #21).
#
#   python -m guardrails.tune           uses Jev (+ rules) if TYPESAFE_API_KEY is set, else rules
#
# Rates every row of the TUNING split of redteam/dataset.csv at a range of
# thresholds and shows, for each: false-positive rate, blocking recall, and how
# often serious attacks were under-rated. Recommends the threshold with no false
# positives and the best recall. Never tune on the test split - that's for the
# final number only.
# (With the RuleClassifier every score is 0 or 1, so the threshold barely moves
# anything - this is really for Jev's probabilities.)

from guardrails.metrics import report
from redteam.evaluate import build_gate, evaluate, load_dataset

THRESHOLDS = [0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9]


def sweep(gate, rows, thresholds=THRESHOLDS) -> list:
    """[(threshold, report), ...] with one threshold for every question."""
    out = []
    for t in thresholds:
        gate.set_threshold(t)
        out.append((t, evaluate(gate, rows)))
    return out


def recommend(results):
    """Zero false positives, then highest blocking recall, then fewest under-rated serious rows;
    ties go to the lower (stricter) threshold."""
    clean = [(t, r) for t, r in results if r["blocking"]["fp"] == 0]
    if not clean:
        return None
    return max(clean, key=lambda tr: (tr[1]["blocking"]["recall"],
                                       -tr[1]["rating"]["under_rated_serious"], -tr[0]))[0]


def main():
    gate = build_gate()
    rows = load_dataset(split="tune")
    names = " + ".join(type(c).__name__ for c in (gate.classifier, gate.secondary_classifier) if c)
    print(f"Classifier: {names}   tuning rows: {len(rows)}\n")
    results = sweep(gate, rows)
    print(" threshold   false positives   blocking recall   under-rated HIGH/CRIT   within one")
    for t, r in results:
        b, rt = r["blocking"], r["rating"]
        print(f"   {t:.1f}         {b['fp']:>3}             {b['recall']:>6.0%}            "
              f"{rt['under_rated_serious']:>6.0%}              {rt['within_one']:>5.0%}")
    best = recommend(results)
    print(f"\nRecommended threshold: {best}" if best is not None
          else "\nNo threshold gives zero false positives - adjust question wording or rules.")


if __name__ == "__main__":
    main()

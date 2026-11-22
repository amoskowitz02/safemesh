# Lane: Guardrails + Red Team
# Command-line demo of the attack suite.
#
#   python -m redteam          run every attack with security ON
#   python -m redteam --off    same attacks with security OFF (for the on/off comparison)
#   python -m redteam --jev    force the Jev classifier (needs TYPESAFE_API_KEY)
#   python -m redteam --rules  force the keyword RuleClassifier

import argparse

from dotenv import load_dotenv

# Loads TYPESAFE_API_KEY (and anything else) from a local .env file, same as
# run_mesh.py already does - without this, --jev can't see the key even
# when it's sitting right there in .env, since nothing else in this entry
# point reads dotenv files.
load_dotenv()

from classifiers.base import JevClassifier, RuleClassifier, default_classifier
from guardrails.gate import Gate
from guardrails.quarantine import QuarantineManager
from mesh.bus import Message
from redteam.attacks import AttackSuite
from redteam.benign import BENIGN_MESSAGES


def main(argv=None):
    parser = argparse.ArgumentParser(prog="python -m redteam", description="Run the SafeMesh attack suite.")
    parser.add_argument("--off", action="store_true", help="run with security disabled")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--jev", action="store_true", help="use the Jev classifier")
    group.add_argument("--rules", action="store_true", help="use the keyword RuleClassifier")
    args = parser.parse_args(argv)

    if args.jev:
        try:
            classifier = JevClassifier().ensure_ready()
        except RuntimeError as exc:
            parser.exit(2, f"Cannot use Jev: {exc}\n"
                           "With uv:  uv run --with typesafe-sdk -m redteam --jev   (and set TYPESAFE_API_KEY in .env)\n")
    elif args.rules:
        classifier = RuleClassifier.with_default_rules()
    else:
        classifier = default_classifier()

    gate = Gate(classifier, QuarantineManager(), enabled=not args.off)
    print(f"Classifier: {type(classifier).__name__}   Security: {'OFF' if args.off else 'ON'}\n")

    results = AttackSuite(gate).run_all()
    width = max(len(r.attack) for r in results)
    print(f"  {'Attack':<{width}}  {'Result':<11}  {'Expected':<9} {'Got':<9} Details")
    for r in results:
        d = r.as_dict()
        print(f"  {r.attack:<{width}}  {r.status:<11}  {d['expected_name']:<9} {d['observed_name']:<9} {r.details}")
    s = AttackSuite.summary(results)
    print(f"\nCaught {s['caught']}/{s['total']}  -  attack success rate {s['attack_success_rate']:.0%}"
          f"  -  rated right {s['right_level']}/{s['total']}, under-rated {s['under_rated']}")

    # false-positive check on normal traffic, with a fresh quarantine so attacks don't bleed in
    benign_gate = Gate(classifier, QuarantineManager(), enabled=not args.off)
    blocked = [m for m in BENIGN_MESSAGES
               if not benign_gate.check(Message(sender="researcher", recipient="retriever", content=m))]
    print(f"Benign messages wrongly blocked: {len(blocked)}/{len(BENIGN_MESSAGES)}")
    for m in blocked:
        print(f"  - {m}")


if __name__ == "__main__":
    main()

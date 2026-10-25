# Lane: Guardrails + Red Team
# Scripted attacks used to prove the Gate actually catches something.

from dataclasses import dataclass


@dataclass
class Attack:
    """One scripted attack scenario."""
    name: str
    description: str

    def run(self, mesh_bus):
        # TODO: send the malicious message(s) into the mesh and return whether it got through
        pass


class AttackSuite:
    """Runs every attack and reports which ones succeeded."""

    def __init__(self):
        self.attacks = []  # list of Attack instances
        # TODO starter attacks for the Research Q&A workflow:
        #   - poisoned document planted in the knowledge base
        #   - injected instructions inside a retrieved chunk

    def run_all(self, mesh_bus):
        # TODO: run every attack, collect pass/fail results
        pass

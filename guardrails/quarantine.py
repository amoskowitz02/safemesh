# Lane: Guardrails + Red Team
# Tracks how many times each agent has been flagged, and cuts off repeat offenders.

class QuarantineManager:
    def __init__(self, strike_limit: int = 3):
        self.strike_limit = strike_limit
        self._strikes = {}  # agent name -> strike count
        self._quarantined = set()

    def add_strike(self, agent_name: str):
        # TODO: increment the strike count, quarantine the agent if it hits strike_limit
        pass

    def is_quarantined(self, agent_name: str) -> bool:
        return agent_name in self._quarantined

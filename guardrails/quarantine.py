# Lane: Guardrails + Red Team
# Tracks how many times each agent has been flagged, and cuts off repeat offenders.

import threading


class QuarantineManager:
    def __init__(self, strike_limit: int = 3):
        if strike_limit < 1:
            raise ValueError("strike_limit must be at least 1")
        self.strike_limit = strike_limit
        self._strikes = {}  # agent name -> strike count
        self._quarantined = set()
        self._lock = threading.Lock()  # GUI and mesh may touch this from different threads

    def add_strike(self, agent_name: str) -> bool:
        """Give `agent_name` a strike. Returns True if the agent is now quarantined."""
        with self._lock:
            self._strikes[agent_name] = self._strikes.get(agent_name, 0) + 1
            if self._strikes[agent_name] >= self.strike_limit:
                self._quarantined.add(agent_name)
            return agent_name in self._quarantined

    def is_quarantined(self, agent_name: str) -> bool:
        with self._lock:
            return agent_name in self._quarantined

    def strikes(self, agent_name: str) -> int:
        with self._lock:
            return self._strikes.get(agent_name, 0)

    def reset(self, agent_name: str = None):
        """Clear strikes + quarantine for one agent, or for everyone if no name given."""
        with self._lock:
            if agent_name is None:
                self._strikes.clear()
                self._quarantined.clear()
            else:
                self._strikes.pop(agent_name, None)
                self._quarantined.discard(agent_name)

    def quarantined_agents(self) -> set:
        with self._lock:
            return set(self._quarantined)

    def snapshot(self) -> dict:
        """agent name -> {"strikes": n, "quarantined": bool}, for the GUI."""
        with self._lock:
            return {
                name: {"strikes": count, "quarantined": name in self._quarantined}
                for name, count in self._strikes.items()
            }

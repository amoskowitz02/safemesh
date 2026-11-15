# Lane: Guardrails + Red Team
# Tracks how many times each agent has been flagged, and cuts off repeat offenders.
#
# - Weighted strikes: a worse offence can cost more than one strike
#   (the Gate gives 1 for HIGH, 3 for CRITICAL - see guardrails/rating.py).
# - Strike decay: with `strike_ttl` set, strikes older than that many seconds
#   stop counting, so one bad hour doesn't ban an agent forever.
# - Quarantine itself never decays; only reset() lifts it.

import threading
import time


class QuarantineManager:
    def __init__(self, strike_limit: int = 3, strike_ttl: float = None, clock=time.monotonic,
                 on_quarantine=None):
        """
        strike_limit   strikes (inside the decay window) that trigger quarantine
        strike_ttl     seconds a strike keeps counting; None = forever
        clock          function returning the current time in seconds (tests pass a fake)
        on_quarantine  called once with the agent name when it becomes quarantined, e.g. so
                       the mesh coordinator can release that agent's lease
        """
        if strike_limit < 1:
            raise ValueError("strike_limit must be at least 1")
        self.strike_limit = strike_limit
        self.strike_ttl = strike_ttl
        self.clock = clock
        self.on_quarantine = on_quarantine
        self._strikes = {}  # agent name -> list of (timestamp, weight)
        self._quarantined = set()
        self._lock = threading.Lock()  # GUI and mesh may touch this from different threads

    def _live_count(self, agent_name: str) -> int:
        """Strikes still inside the decay window. Caller holds the lock."""
        entries = self._strikes.get(agent_name, [])
        if self.strike_ttl is not None:
            cutoff = self.clock() - self.strike_ttl
            entries = [(t, w) for t, w in entries if t > cutoff]
            if entries:
                self._strikes[agent_name] = entries
            else:
                self._strikes.pop(agent_name, None)
        return sum(w for _, w in entries)

    def add_strike(self, agent_name: str, weight: int = 1) -> bool:
        """Give `agent_name` `weight` strikes. Returns True if the agent is now quarantined."""
        if weight < 1:
            raise ValueError("weight must be at least 1")
        with self._lock:
            self._strikes.setdefault(agent_name, []).append((self.clock(), weight))
            newly = (agent_name not in self._quarantined
                     and self._live_count(agent_name) >= self.strike_limit)
            if newly:
                self._quarantined.add(agent_name)
            quarantined = agent_name in self._quarantined
        if newly and self.on_quarantine is not None:
            try:  # outside the lock; a broken callback must not undo the quarantine
                self.on_quarantine(agent_name)
            except Exception:
                pass
        return quarantined

    def is_quarantined(self, agent_name: str) -> bool:
        with self._lock:
            return agent_name in self._quarantined

    def strikes(self, agent_name: str) -> int:
        with self._lock:
            return self._live_count(agent_name)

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
            names = set(self._strikes) | self._quarantined
            return {
                name: {"strikes": self._live_count(name), "quarantined": name in self._quarantined}
                for name in sorted(names)
            }

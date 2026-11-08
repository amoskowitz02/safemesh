# Lane: Guardrails + Red Team
# Per-agent rate limiting with a token bucket.
#
# Each agent has a bucket of `capacity` tokens. Every message spends one.
# Tokens refill at one per `refill_seconds`. An empty bucket = message refused.
# This stops a compromised agent from flooding the mesh.

import threading
import time


class TokenBucket:
    def __init__(self, capacity: int, refill_seconds: float, clock=time.monotonic):
        if capacity < 1 or refill_seconds <= 0:
            raise ValueError("capacity must be >= 1 and refill_seconds > 0")
        self.capacity = capacity
        self.refill_seconds = refill_seconds
        self.clock = clock
        self.tokens = float(capacity)
        self.updated = clock()

    def _refill(self):
        now = self.clock()
        self.tokens = min(self.capacity, self.tokens + (now - self.updated) / self.refill_seconds)
        self.updated = now

    def take(self) -> bool:
        """Spend one token if there is one. Returns False when the bucket is empty."""
        self._refill()
        if self.tokens >= 1:
            self.tokens -= 1
            return True
        return False


class RateLimiter:
    """One TokenBucket per agent name."""

    def __init__(self, capacity: int = 20, refill_seconds: float = 3.0, clock=time.monotonic):
        self.capacity = capacity
        self.refill_seconds = refill_seconds
        self.clock = clock
        self._buckets = {}
        self._lock = threading.Lock()

    def allow(self, agent_name: str) -> bool:
        with self._lock:
            bucket = self._buckets.get(agent_name)
            if bucket is None:
                bucket = self._buckets[agent_name] = TokenBucket(self.capacity, self.refill_seconds, self.clock)
            return bucket.take()

    def reset(self, agent_name: str = None):
        with self._lock:
            if agent_name is None:
                self._buckets.clear()
            else:
                self._buckets.pop(agent_name, None)

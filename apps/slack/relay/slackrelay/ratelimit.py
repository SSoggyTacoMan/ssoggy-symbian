"""Rate limits, both directions.

* TokenBucket: what the *phone* may send (messages, edits, reactions). The phone must never
  be able to spam Slack, and a human-paced account is less likely to be flagged.
* backoff/retry_after: how the relay reacts to Slack's own 429s (a port of slacklet's
  RateLimitInterceptor: honour Retry-After up to 30 s, at most two retries) plus per-method
  soft limits and jittered backoff for reconnects.
"""

from __future__ import annotations

import random
import time


class TokenBucket:
    def __init__(self, burst: int, interval: float, clock=time.monotonic):
        self.capacity = float(burst)
        self.interval = interval  # seconds per token
        self.tokens = float(burst)
        self.clock = clock
        self.updated = clock()

    def _refill(self) -> None:
        now = self.clock()
        self.tokens = min(self.capacity, self.tokens + (now - self.updated) / self.interval)
        self.updated = now

    def take(self) -> float:
        """Consume a token. Returns 0 on success, else seconds until one is available."""
        self._refill()
        if self.tokens >= 1:
            self.tokens -= 1
            return 0.0
        return round((1 - self.tokens) * self.interval, 2)


MAX_RETRIES = 2          # slacklet RateLimitInterceptor.maxRetries
MAX_WAIT = 30.0          # longer Retry-After than this: give up and report it
DEFAULT_WAIT = 1.0


def retry_after(header: str | None) -> float:
    try:
        return max(0.0, float(header)) if header not in (None, "") else DEFAULT_WAIT
    except ValueError:
        return DEFAULT_WAIT


def backoff(attempt: int, base: float = 1.0, cap: float = 60.0, rnd=random.random) -> float:
    """Exponential backoff with full jitter: attempt 0 -> up to 1 s, then 2, 4, … capped."""
    return min(cap, base * (2 ** attempt)) * (0.5 + rnd() / 2)


# Minimum spacing between calls of one Slack method (seconds). Slack's tiers allow far
# more; these keep a single human-looking account well below them.
SOFT_LIMITS = {
    "chat.postMessage": 1.0,
    "chat.update": 1.0,
    "chat.delete": 1.0,
    "reactions.add": 0.5,
    "reactions.remove": 0.5,
    "search.modules": 2.0,
    "users.info": 0.05,
    "conversations.history": 0.2,
    "conversations.replies": 0.2,
    "client.counts": 2.0,
}


class SoftLimiter:
    def __init__(self, limits: dict[str, float] | None = None, clock=time.monotonic):
        self.limits = SOFT_LIMITS if limits is None else limits
        self.clock = clock
        self.last: dict[str, float] = {}

    def delay(self, method: str) -> float:
        """Seconds to wait before calling `method` now; records the call at its slot."""
        gap = self.limits.get(method, 0.0)
        now = self.clock()
        slot = max(now, self.last.get(method, -1e9) + gap)
        self.last[method] = slot
        return slot - now

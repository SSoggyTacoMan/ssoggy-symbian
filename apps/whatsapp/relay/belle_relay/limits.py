"""Per-key send limits. Hard rules: nothing here can be configured away from the phone.

Policy (docs/PLAN.md §3):
  * at least 3 s between two sends
  * token bucket: 5 tokens, refilled 1 per 12 s
  * at most 60 sends per rolling hour and 300 per rolling day
  * 3 refusals ("strikes") within 10 minutes -> 15 minute cool-down
"""

from __future__ import annotations

import math
from dataclasses import dataclass

MIN_GAP = 3.0
BUCKET_SIZE = 5.0
REFILL_EVERY = 12.0
PER_HOUR = 60
PER_DAY = 300
STRIKES_FOR_COOLDOWN = 3
STRIKE_WINDOW = 600
COOLDOWN = 900


# Slow mode (admin slow <name> on): for a number that showed signs of trouble. Stricter, never looser.
SLOW_MIN_GAP = 10.0
SLOW_PER_HOUR = 20
SLOW_PER_DAY = 100

REASONS = frozenset({"too_fast", "burst", "hourly_cap", "daily_cap"})  # every Decision.reason a refusal carries

@dataclass(frozen=True)
class Decision:
    allowed: bool
    retry_after: int = 0
    reason: str = ""


def _bucket_level(history: list[float], now: float) -> float:
    tokens, last = BUCKET_SIZE, None
    for t in history:
        if last is not None:
            tokens = min(BUCKET_SIZE, tokens + (t - last) / REFILL_EVERY)
        tokens -= 1
        last = t
    if last is not None:
        tokens = min(BUCKET_SIZE, tokens + (now - last) / REFILL_EVERY)
    return tokens


def _window_wait(history: list[float], now: float, window: int, cap: int) -> int:
    recent = [t for t in history if t > now - window]
    if len(recent) < cap:
        return 0
    # the oldest send that has to age out before one more is allowed
    oldest = recent[len(recent) - cap]
    return max(1, math.ceil(oldest + window - now))


def check_send_allowed(history: list[float], now: float, slow: bool = False) -> Decision:
    """history: timestamps of this key's accepted sends, oldest first (last 24 h is enough)."""
    gap = SLOW_MIN_GAP if slow else MIN_GAP
    if history and now - history[-1] < gap:
        return Decision(False, math.ceil(gap - (now - history[-1])), "too_fast")
    tokens = _bucket_level(history, now)
    if tokens < 1:
        return Decision(False, max(1, math.ceil((1 - tokens) * REFILL_EVERY)), "burst")
    wait = _window_wait(history, now, 3600, SLOW_PER_HOUR if slow else PER_HOUR)
    if wait:
        return Decision(False, wait, "hourly_cap")
    wait = _window_wait(history, now, 86400, SLOW_PER_DAY if slow else PER_DAY)
    if wait:
        return Decision(False, wait, "daily_cap")
    return Decision(True)


def cooldown_after_strikes(strike_times: list[int], now: int) -> int:
    """Returns the cool-down end time if the recent strikes earn one, else 0."""
    recent = [t for t in strike_times if t > now - STRIKE_WINDOW]
    return now + COOLDOWN if len(recent) >= STRIKES_FOR_COOLDOWN else 0

"""Fixed-memory, per-worker limits for the single shared workspace.

No client identifiers or forwarded headers are retained/trusted. Limits reset
on worker restart and multiply with worker count; this is not distributed storage.
"""
from collections import deque
import math
from threading import Lock
import time


class RequestLimits:
    def __init__(self, login_limit=10, ai_limit=10, window=60, clock=time.monotonic):
        self.limits = {"login": login_limit, "ai": ai_limit}
        self.events = {key: deque() for key in self.limits}
        self.window = window
        self.clock = clock
        self.lock = Lock()

    def check(self, group):
        """Return zero if allowed, otherwise the number of seconds to wait."""
        with self.lock:
            now = self.clock()
            events = self.events[group]
            while events and events[0] <= now - self.window:
                events.popleft()
            if len(events) >= self.limits[group]:
                return max(1, math.ceil(events[0] + self.window - now))
            events.append(now)
            return 0

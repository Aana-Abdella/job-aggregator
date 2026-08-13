"""Rate limiting utilities."""

import time
from collections import deque
from typing import Deque, Dict


class RateLimiter:
    """Simple rate limiter using token bucket algorithm."""

    def __init__(self, max_calls: int, time_window: int):
        """
        Initialize rate limiter.

        Args:
            max_calls: Maximum number of calls allowed
            time_window: Time window in seconds
        """
        self.max_calls = max_calls
        self.time_window = time_window
        self._calls: Deque[float] = deque()

    def is_allowed(self) -> bool:
        """Check if a call is allowed under rate limit."""
        now = time.time()
        # Remove calls outside the time window
        while self._calls and self._calls[0] < now - self.time_window:
            self._calls.popleft()

        # Check if we can make a call
        if len(self._calls) < self.max_calls:
            self._calls.append(now)
            return True
        return False

    def wait_if_needed(self) -> None:
        """Wait if rate limit is exceeded."""
        while not self.is_allowed():
            time.sleep(0.1)


class MultiRateLimiter:
    """Rate limiter for multiple identifiers (e.g., per user, per IP)."""

    def __init__(self, max_calls: int, time_window: int):
        """Initialize multi-rate limiter."""
        self.max_calls = max_calls
        self.time_window = time_window
        self._limiters: Dict[str, RateLimiter] = {}

    def is_allowed(self, identifier: str) -> bool:
        """Check if a call is allowed for the given identifier."""
        if identifier not in self._limiters:
            self._limiters[identifier] = RateLimiter(self.max_calls, self.time_window)
        return self._limiters[identifier].is_allowed()

    def wait_if_needed(self, identifier: str) -> None:
        """Wait if rate limit is exceeded for identifier."""
        if identifier not in self._limiters:
            self._limiters[identifier] = RateLimiter(self.max_calls, self.time_window)
        self._limiters[identifier].wait_if_needed()

    def reset(self, identifier: str) -> None:
        """Reset rate limiter for identifier."""
        if identifier in self._limiters:
            self._limiters[identifier]._calls.clear()

    def reset_all(self) -> None:
        """Reset all rate limiters."""
        self._limiters.clear()

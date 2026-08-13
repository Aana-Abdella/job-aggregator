"""Caching utilities and decorators."""

import functools
import hashlib
import json
from typing import Any, Callable, Optional, TypeVar

T = TypeVar("T")


class SimpleCache:
    """Simple in-memory cache with TTL support."""

    def __init__(self, ttl_seconds: int = 3600):
        """Initialize cache with TTL."""
        self.ttl_seconds = ttl_seconds
        self._cache: dict[str, tuple[Any, float]] = {}

    def get(self, key: str) -> Optional[Any]:
        """Get value from cache if not expired."""
        if key not in self._cache:
            return None
        value, timestamp = self._cache[key]
        import time

        if time.time() - timestamp > self.ttl_seconds:
            del self._cache[key]
            return None
        return value

    def set(self, key: str, value: Any) -> None:
        """Set value in cache."""
        import time

        self._cache[key] = (value, time.time())

    def clear(self) -> None:
        """Clear all cache entries."""
        self._cache.clear()


def generate_cache_key(*args: Any, **kwargs: Any) -> str:
    """Generate cache key from function arguments."""
    key_data = {
        "args": str(args),
        "kwargs": str(sorted(kwargs.items())),
    }
    key_string = json.dumps(key_data, default=str, sort_keys=True)
    return hashlib.md5(key_string.encode()).hexdigest()


def cache_result(ttl_seconds: int = 3600) -> Callable:
    """Decorator to cache function results."""

    def decorator(func: Callable[..., T]) -> Callable[..., T]:
        _cache = SimpleCache(ttl_seconds)

        @functools.wraps(func)
        def wrapper(*args: Any, **kwargs: Any) -> T:
            cache_key = generate_cache_key(*args, **kwargs)
            cached = _cache.get(cache_key)
            if cached is not None:
                return cached

            result = func(*args, **kwargs)
            _cache.set(cache_key, result)
            return result

        wrapper.cache_clear = _cache.clear  # type: ignore
        return wrapper

    return decorator

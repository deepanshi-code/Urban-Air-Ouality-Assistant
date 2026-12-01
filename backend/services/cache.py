"""Small bounded TTL cache to avoid re-calling upstream APIs for the same location."""

from __future__ import annotations

import time
from collections import OrderedDict
from typing import Generic, TypeVar

V = TypeVar("V")


class TTLCache(Generic[V]):
    """LRU-bounded, time-expiring cache. Safe for use within a single asyncio event loop."""

    def __init__(self, ttl_seconds: float, max_entries: int = 256) -> None:
        self.ttl = ttl_seconds
        self.max_entries = max_entries
        self._data: OrderedDict[str, tuple[float, V]] = OrderedDict()

    def get(self, key: str, now: float | None = None) -> V | None:
        """Return the live value for key (refreshing its LRU position), or None if absent/expired."""
        now = time.monotonic() if now is None else now
        item = self._data.get(key)
        if item is None:
            return None
        expires_at, value = item
        if expires_at <= now:
            del self._data[key]
            return None
        self._data.move_to_end(key)
        return value

    def set(self, key: str, value: V, now: float | None = None) -> None:
        """Store value for ttl seconds, evicting least-recently-used entries beyond max_entries."""
        now = time.monotonic() if now is None else now
        self._data[key] = (now + self.ttl, value)
        self._data.move_to_end(key)
        while len(self._data) > self.max_entries:
            self._data.popitem(last=False)

    def clear(self) -> None:
        """Remove every entry."""
        self._data.clear()

    def __len__(self) -> int:
        return len(self._data)

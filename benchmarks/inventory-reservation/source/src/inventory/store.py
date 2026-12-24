import threading
import time


class StockStore:
    """In-memory stand-in for a remote stock database. Every method is atomic."""

    def __init__(self, levels: dict[str, int], latency: float = 0.0) -> None:
        self._levels = dict(levels)
        self._latency = latency
        self._lock = threading.Lock()

    def get(self, sku: str) -> int:
        with self._lock:
            level = self._levels[sku]
        time.sleep(self._latency)
        return level

    def set(self, sku: str, level: int) -> None:
        time.sleep(self._latency)
        with self._lock:
            self._levels[sku] = level

    def compare_and_set(self, sku: str, expected: int, level: int) -> bool:
        """Write `level` only if the current level is `expected`. Returns whether it
        was written."""
        time.sleep(self._latency)
        with self._lock:
            if self._levels[sku] != expected:
                return False
            self._levels[sku] = level
            return True

"""Slows down password guessing. Counts are kept in memory, so a restart clears them."""
import threading
import time

WINDOW_SECONDS = 300
PER_ACCOUNT, PER_ADDRESS = 5, 30

_failures: dict[tuple, list[float]] = {}
_lock = threading.Lock()


def _keys(email: str, address: str) -> dict[tuple, int]:
    # The account limit is per address, so a stranger cannot lock an official out.
    return {(email, address): PER_ACCOUNT, (address,): PER_ADDRESS}


def blocked(email: str, address: str) -> bool:
    limit = time.monotonic() - WINDOW_SECONDS
    with _lock:
        for key in [k for k, times in _failures.items() if times[-1] < limit]:
            del _failures[key]
        return any(sum(t >= limit for t in _failures.get(k, ())) >= n for k, n in _keys(email, address).items())


def failed(email: str, address: str) -> None:
    with _lock:
        for key in _keys(email, address):
            _failures[key] = [*_failures.get(key, ())[-PER_ADDRESS:], time.monotonic()]


def succeeded(email: str, address: str) -> None:
    with _lock:
        _failures.pop((email, address), None)

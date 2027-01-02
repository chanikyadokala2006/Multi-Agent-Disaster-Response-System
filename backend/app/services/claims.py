"""Which official is handling which decision, so that two people do not work on the same one.

A claim is a short hold, not a decision, so it lives in memory: a restart puts everything back in the list.
It belongs to the request and not to one plan, so it survives when the agents replace the plan.
"""
import threading
import time

from app.models.tables import Recommendation, User

HOLD_SECONDS = 120

_claims: dict[tuple, tuple[int, str, float]] = {}  # decision: (user id, name, when it ends)
_lock = threading.Lock()


def key(rec: Recommendation) -> tuple:
    return rec.kind, rec.sos_request_id, rec.disaster_id


def _holder(decision: tuple) -> tuple[int, str, float] | None:
    claim = _claims.get(decision)
    return claim if claim and claim[2] > time.monotonic() else None


def take(decision: tuple, user: User) -> str | None:
    """Claim a decision, or start the time again. Returns the other official's name if it is theirs.

    Everyone holds one decision at a time, so opening the next one puts the last one back.
    """
    with _lock:
        claim = _holder(decision)
        if claim and claim[0] != user.id:
            return claim[1]
        _drop_all(user.id)
        _claims[decision] = (user.id, user.name, time.monotonic() + HOLD_SECONDS)
        return None


def other(decision: tuple, user: User) -> str | None:
    """The name of another official who is handling this now."""
    with _lock:
        claim = _holder(decision)
        return claim[1] if claim and claim[0] != user.id else None


def shown(decision: tuple, user: User) -> dict | None:
    with _lock:
        claim = _holder(decision)
        return claim and {"name": claim[1], "mine": claim[0] == user.id, "seconds_left": round(claim[2] - time.monotonic())}


def release(user_id: int) -> None:
    with _lock:
        _drop_all(user_id)


def finish(decision: tuple) -> None:
    with _lock:
        _claims.pop(decision, None)


def _drop_all(user_id: int) -> None:
    for decision in [d for d, claim in _claims.items() if claim[0] == user_id]:
        del _claims[decision]

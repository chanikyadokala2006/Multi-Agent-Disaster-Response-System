"""Password hashing (scrypt) and random login tokens. Only token hashes are stored."""
import hashlib
import hmac
import os
import secrets
from datetime import timedelta, timezone

from sqlalchemy import delete
from sqlalchemy.orm import Session

from app.models.tables import LoginSession, User, now

SESSION_HOURS = 12


def _scrypt(password: str, salt: bytes) -> bytes:
    return hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1)


def hash_password(password: str) -> str:
    salt = os.urandom(16)
    return f"{salt.hex()}${_scrypt(password, salt).hex()}"


def check_password(password: str, stored: str) -> bool:
    salt, _, digest = stored.partition("$")
    if not digest:
        return False  # accounts with no usable password, such as the simulator's
    return hmac.compare_digest(_scrypt(password, bytes.fromhex(salt)).hex(), digest)


def _digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def open_session(db: Session, user: User) -> str:
    token = secrets.token_urlsafe(32)
    db.execute(delete(LoginSession).where(LoginSession.expires_at < now()))
    db.add(LoginSession(token_hash=_digest(token), user_id=user.id,
                        expires_at=now() + timedelta(hours=SESSION_HOURS)))
    return token


def user_for_token(db: Session, token: str) -> User | None:
    found = db.get(LoginSession, _digest(token))
    if not found:
        return None
    expires = found.expires_at
    if expires.tzinfo is None:
        expires = expires.replace(tzinfo=timezone.utc)
    return db.get(User, found.user_id) if expires > now() else None


def remove_access(db: Session, user: User) -> None:
    """The account stays, because past decisions point to it, but nobody can log in to it."""
    user.password_hash = "!"
    db.execute(delete(LoginSession).where(LoginSession.user_id == user.id))


def close_session(db: Session, token: str) -> None:
    db.execute(delete(LoginSession).where(LoginSession.token_hash == _digest(token)))

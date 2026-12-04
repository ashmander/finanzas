"""Password hashing (Argon2id), opaque session tokens (research.md R5) and the system clock."""

import hashlib
import secrets
from datetime import UTC, datetime

from argon2 import PasswordHasher as _Argon2
from argon2.exceptions import InvalidHashError, VerificationError


class Argon2PasswordHasher:
    def __init__(self) -> None:
        self._argon2 = _Argon2()  # argon2id with library-recommended parameters

    def hash(self, password: str) -> str:
        return self._argon2.hash(password)

    def verify(self, password_hash: str, password: str) -> bool:
        try:
            return self._argon2.verify(password_hash, password)
        except (VerificationError, InvalidHashError):
            return False


class SecureTokenService:
    """256-bit random tokens; only their SHA-256 is stored server-side."""

    def new_token(self) -> str:
        return secrets.token_urlsafe(32)

    def hash_token(self, token: str) -> str:
        return hashlib.sha256(token.encode()).hexdigest()


class SystemClock:
    def now(self) -> datetime:
        return datetime.now(UTC)

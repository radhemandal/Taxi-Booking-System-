"""Password hashing and brute-force protection.

Passwords are never stored or logged in clear text. Each record keeps a
PBKDF2-HMAC-SHA256 digest with its own random 16-byte salt:

    pbkdf2_sha256$210000$<salt hex>$<digest hex>
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
import threading
import time

from . import config

SCHEME = "pbkdf2_sha256"
SALT_BYTES = 16
_MIN_ITERATIONS = 10_000
_MAX_ITERATIONS = 2_000_000


def hash_password(password: str, *, iterations: int = config.PBKDF2_ITERATIONS) -> str:
    """Return a salted, stretched digest for *password*."""
    if not isinstance(password, str) or not password:
        raise ValueError("Password must be a non-empty string.")
    salt = secrets.token_bytes(SALT_BYTES)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
    return f"{SCHEME}${iterations}${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    """Constant-time check of *password* against a stored digest string."""
    if not isinstance(password, str) or not isinstance(stored, str) or not password:
        return False
    try:
        scheme, iterations_text, salt_hex, digest_hex = stored.split("$")
        if scheme != SCHEME:
            return False
        iterations = int(iterations_text)
        if not _MIN_ITERATIONS <= iterations <= _MAX_ITERATIONS:
            return False
        salt = bytes.fromhex(salt_hex)
        expected = bytes.fromhex(digest_hex)
    except (ValueError, TypeError):
        return False
    if len(salt) != SALT_BYTES or len(expected) != hashlib.sha256().digest_size:
        return False
    candidate = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
    return hmac.compare_digest(candidate, expected)


class LoginThrottle:
    """In-memory failed-login limiter (per account identifier)."""

    def __init__(
        self,
        max_attempts: int = config.MAX_LOGIN_ATTEMPTS,
        lockout_seconds: int = config.LOCKOUT_SECONDS,
        clock=time.monotonic,
    ) -> None:
        self.max_attempts = max_attempts
        self.lockout_seconds = lockout_seconds
        self._clock = clock
        self._lock = threading.Lock()
        self._failures: dict[str, list[float]] = {}
        self._blocked_until: dict[str, float] = {}

    @staticmethod
    def _key(identifier: str) -> str:
        return (identifier or "").strip().lower()

    def is_locked(self, identifier: str) -> tuple[bool, int]:
        """Return ``(locked, seconds_remaining)`` for *identifier*."""
        key = self._key(identifier)
        now = self._clock()
        with self._lock:
            until = self._blocked_until.get(key)
            if until is None:
                return False, 0
            if until <= now:
                self._blocked_until.pop(key, None)
                self._failures.pop(key, None)
                return False, 0
            return True, int(until - now) + 1

    def register_failure(self, identifier: str) -> None:
        key = self._key(identifier)
        now = self._clock()
        with self._lock:
            window_start = now - self.lockout_seconds
            attempts = [stamp for stamp in self._failures.get(key, []) if stamp >= window_start]
            attempts.append(now)
            self._failures[key] = attempts
            if len(attempts) >= self.max_attempts:
                self._blocked_until[key] = now + self.lockout_seconds
                self._failures[key] = []

    def reset(self, identifier: str) -> None:
        key = self._key(identifier)
        with self._lock:
            self._failures.pop(key, None)
            self._blocked_until.pop(key, None)

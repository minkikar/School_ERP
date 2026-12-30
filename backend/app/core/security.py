import hashlib
import hmac
import re
import secrets
import time
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

from app.core.config import settings
from app.core.errors import AppError, invalid

# Argon2id. Tests use a cheap setting because they create hundreds of accounts.
_hasher = PasswordHasher(time_cost=1, memory_cost=1024, parallelism=1) if settings.is_test else PasswordHasher()
_DUMMY_HASH = _hasher.hash("satrika-timing-equaliser")
# A familiar word with digits or symbols around it is still an easy guess.
_COMMON = {"", "password", "passwort", "qwerty", "qwertyuiop", "welcome", "school", "teacher", "student", "parent", "principal", "admin", "administrator", "satrika", "india", "letmein", "iloveyou"}


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(stored: str | None, password: str) -> bool:
    """Always does the hashing work, so a missing account takes as long as a wrong password."""
    try:
        _hasher.verify(stored or _DUMMY_HASH, password)
        return stored is not None
    except (VerificationError, InvalidHashError):
        return False


def check_password_strength(password: str, *related: str | None) -> None:
    lowered = password.lower()
    if len(password) < 10:
        raise invalid("Choose a longer password.", password="Use at least 10 characters.")  # noqa: S106
    if len(password) > 128:
        raise invalid("Choose a shorter password.", password="Use at most 128 characters.")  # noqa: S106
    if re.sub(r"[^a-z]", "", lowered) in _COMMON or len(set(password)) < 5:
        raise invalid("That password is too easy to guess.", password="Too easy to guess.")  # noqa: S106
    for value in related:
        stem = re.split(r"[@\s]", value.lower())[0] if value else ""
        if len(stem) >= 4 and stem in lowered:
            raise invalid("Don't use your name or email in the password.", password="Contains your name or email.")  # noqa: S106


def new_token() -> str:
    return secrets.token_urlsafe(32)


def digest(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def same(a: str, b: str) -> bool:
    return hmac.compare_digest(a.encode(), b.encode())


def issue_access_token(user_id: uuid.UUID, session_id: uuid.UUID) -> tuple[str, int]:
    now = datetime.now(UTC)
    seconds = settings.access_token_minutes * 60
    claims = {"sub": str(user_id), "sid": str(session_id), "iat": now, "exp": now + timedelta(seconds=seconds),
              "iss": "satrika", "aud": "satrika-api"}
    return jwt.encode(claims, settings.secret_key.get_secret_value(), algorithm="HS256"), seconds


def read_access_token(token: str) -> dict[str, Any]:
    try:
        return jwt.decode(token, settings.secret_key.get_secret_value(), algorithms=["HS256"],
                          audience="satrika-api", issuer="satrika", options={"require": ["exp", "sub", "sid"]})
    except jwt.PyJWTError as exc:
        raise AppError(401, "unauthenticated", "Your session has expired. Sign in again.") from exc


def sign_link(purpose: str, subject: str, seconds: int = 300) -> str:
    """Short-lived signature for file links, which browsers open without an Authorization header."""
    expires = int(time.time()) + seconds
    key = settings.secret_key.get_secret_value().encode()
    mac = hmac.new(key, f"{purpose}:{subject}:{expires}".encode(), hashlib.sha256).hexdigest()
    return f"{expires}.{mac}"


def check_link(purpose: str, subject: str, token: str) -> bool:
    expires, _, mac = token.partition(".")
    if not expires.isdigit() or int(expires) < time.time():
        return False
    key = settings.secret_key.get_secret_value().encode()
    expected = hmac.new(key, f"{purpose}:{subject}:{expires}".encode(), hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, mac)

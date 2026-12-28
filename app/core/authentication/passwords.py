"""Password hashing (Argon2id) and password rules."""
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

from app.common.errors import ValidationError

MIN_LENGTH, MAX_LENGTH = 10, 128
COMMON = {
    "1234567890", "0123456789", "password12", "password123", "password1234",
    "qwertyuiop", "administrator", "welcome123", "iloveyou12", "abcdefghij",
}
_hasher = PasswordHasher()
_unused_hash = _hasher.hash("no account has this password")


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify(password_hash: str | None, password: str) -> bool:
    """Takes the same time when there is no account, so emails cannot be probed."""
    try:
        matches = _hasher.verify(password_hash or _unused_hash, password)
    except (VerificationError, InvalidHashError):
        return False
    return matches and password_hash is not None


def needs_rehash(password_hash: str) -> bool:
    return _hasher.check_needs_rehash(password_hash)


def check_rules(password: str, user, field: str = "password") -> None:
    lowered = password.lower()
    problem = None
    if len(password) < MIN_LENGTH:
        problem = f"Use at least {MIN_LENGTH} characters."
    elif len(password) > MAX_LENGTH:
        problem = f"Use at most {MAX_LENGTH} characters."
    elif (lowered in COMMON or len(set(lowered)) < 4
          or lowered in (user.email, user.email.split("@")[0], user.full_name.lower())):
        problem = "This password is too easy to guess."
    if problem:
        raise ValidationError(fields={field: [problem]})

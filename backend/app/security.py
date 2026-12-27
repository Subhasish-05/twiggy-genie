from __future__ import annotations

import hashlib
import hmac
import secrets
from datetime import datetime, timedelta, timezone
from sqlalchemy.orm import Session
from app.models import ApiToken, User

PBKDF2_ROUNDS = 480_000


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def issue_token(db: Session, user: User, days_valid: int = 30) -> str:
    raw = secrets.token_urlsafe(36)
    record = ApiToken(
        token_hash=hash_token(raw),
        user_id=user.id,
        expires_at=datetime.now(timezone.utc) + timedelta(days=days_valid),
        revoked=False,
    )
    db.add(record)
    db.commit()
    return raw


def hash_password(plain: str) -> str:
    """PBKDF2-SHA256 password hash using a random salt (stdlib-only)."""
    salt = secrets.token_bytes(16)
    derived = hashlib.pbkdf2_hmac("sha256", plain.encode("utf-8"), salt, PBKDF2_ROUNDS)
    return f"pbkdf2_sha256${PBKDF2_ROUNDS}${salt.hex()}${derived.hex()}"


def verify_password(plain: str, stored: str | None) -> bool:
    if not stored:
        return False
    try:
        algorithm, rounds_text, salt_hex, expected_hex = stored.split("$", 3)
        if algorithm != "pbkdf2_sha256":
            return False
        rounds = int(rounds_text)
        salt = bytes.fromhex(salt_hex)
        expected = bytes.fromhex(expected_hex)
        actual = hashlib.pbkdf2_hmac("sha256", plain.encode("utf-8"), salt, rounds)
        return hmac.compare_digest(actual, expected)
    except (ValueError, TypeError):
        return False


def token_record_is_valid(record: ApiToken | None) -> bool:
    if record is None or record.revoked:
        return False
    expires = record.expires_at
    if expires.tzinfo is None:
        expires = expires.replace(tzinfo=timezone.utc)
    return expires > datetime.now(timezone.utc)


def find_user_by_token(db: Session, token: str) -> User | None:
    record = db.get(ApiToken, hash_token(token))
    if not token_record_is_valid(record):
        return None
    return db.get(User, record.user_id)

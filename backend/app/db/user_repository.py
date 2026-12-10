import hashlib
import hmac
import os
import sqlite3
import uuid
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator


@dataclass(frozen=True)
class LocalUserRecord:
    """Stored user record for local development authentication."""

    id: str
    email: str
    password_hash: str
    created_at: str


def _hash_password(password: str, salt: bytes | None = None) -> str:
    actual_salt = salt or os.urandom(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), actual_salt, 100_000)
    return f"{actual_salt.hex()}${digest.hex()}"


def _verify_password(password: str, stored_hash: str) -> bool:
    try:
        salt_hex, digest_hex = stored_hash.split("$", 1)
        salt = bytes.fromhex(salt_hex)
        expected = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, 100_000).hex()
        return hmac.compare_digest(expected, digest_hex)
    except ValueError:
        return False


class SQLiteUserRepository:
    """SQLite-backed user store for local development when Supabase is not configured."""

    def __init__(self, db_path: str) -> None:
        self.db_path = Path(db_path)

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        finally:
            conn.close()

    def init_db(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS users (
                    id TEXT PRIMARY KEY,
                    email TEXT NOT NULL UNIQUE,
                    password_hash TEXT NOT NULL,
                    created_at TEXT NOT NULL
                )
                """
            )
            conn.execute("CREATE INDEX IF NOT EXISTS idx_users_email ON users (email)")

    def get_by_email(self, email: str) -> LocalUserRecord | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT id, email, password_hash, created_at FROM users WHERE email = ?",
                (email.lower(),),
            ).fetchone()
        if not row:
            return None
        return LocalUserRecord(
            id=row["id"],
            email=row["email"],
            password_hash=row["password_hash"],
            created_at=row["created_at"],
        )

    def create_user(self, email: str, password: str) -> LocalUserRecord:
        normalized_email = email.lower()
        if self.get_by_email(normalized_email) is not None:
            raise ValueError("An account with this email already exists")

        user_id = str(uuid.uuid4())
        created_at = datetime.now(timezone.utc).isoformat()
        password_hash = _hash_password(password)

        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO users (id, email, password_hash, created_at)
                VALUES (?, ?, ?, ?)
                """,
                (user_id, normalized_email, password_hash, created_at),
            )
        return LocalUserRecord(
            id=user_id,
            email=normalized_email,
            password_hash=password_hash,
            created_at=created_at,
        )

    def authenticate(self, email: str, password: str) -> LocalUserRecord | None:
        user = self.get_by_email(email)
        if user is None or not _verify_password(password, user.password_hash):
            return None
        return user

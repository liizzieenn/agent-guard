"""პაროლები, სესიები, ელფოსტის/ტელეფონის ნორმალიზაცია და შესვლის მცდელობების ლიმიტი."""
from __future__ import annotations

import hashlib
import hmac
import re
import secrets
import sqlite3
import time
from datetime import datetime, timedelta, timezone
from typing import Dict, List, Optional

SESSION_COOKIE = "store_session"

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")

# ---------- პაროლი (PBKDF2-SHA256, სტანდარტული ბიბლიოთეკიდან, მუშაობს ყველა Python-ზე) ----------

_PBKDF2_ITERATIONS = 600_000  # OWASP-ის რეკომენდაცია


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, _PBKDF2_ITERATIONS)
    return f"pbkdf2_sha256${_PBKDF2_ITERATIONS}${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        scheme, iterations, salt_hex, digest_hex = stored.split("$")
        iterations_count = int(iterations)
    except ValueError:
        return False
    if scheme != "pbkdf2_sha256":
        return False
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), bytes.fromhex(salt_hex), iterations_count)
    return hmac.compare_digest(digest.hex(), digest_hex)


# ---------- ელფოსტა და ტელეფონი ----------

def normalize_email(raw: str) -> Optional[str]:
    email = raw.strip().lower()
    return email if _EMAIL_RE.match(email) and len(email) <= 254 else None


def normalize_phone(raw: str) -> Optional[str]:
    """ბრუნდება E.164 (+995555123456) ან None.

    "555 12 34 56", "0555123456", "+995 555 12 34 56", "995555123456" -> +995555123456.
    სხვა ქვეყნის ნომერი მხოლოდ + ნიშნით: "+49 1512 3456789".
    """
    text = raw.strip()
    digits = re.sub(r"\D", "", text)
    if text.startswith("+") and not digits.startswith("995"):
        return "+" + digits if 8 <= len(digits) <= 15 else None
    if digits.startswith("995") and len(digits) == 12:
        digits = digits[3:]
    if digits.startswith("0"):
        digits = digits[1:]
    return "+995" + digits if re.fullmatch(r"5\d{8}", digits) else None


def classify_identifier(raw: str):
    """"email" ან "phone" და ნორმალიზებული მნიშვნელობა; არასწორზე (None, None)."""
    if "@" in raw:
        email = normalize_email(raw)
        return ("email", email) if email else (None, None)
    phone = normalize_phone(raw)
    return ("phone", phone) if phone else (None, None)


# ---------- სესიები ----------

def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("ascii")).hexdigest()


def create_session(conn: sqlite3.Connection, user_id: int, days: int) -> str:
    token = secrets.token_urlsafe(32)
    now = datetime.now(timezone.utc)
    conn.execute(
        "INSERT INTO sessions (token_hash, user_id, created_at, expires_at) VALUES (?, ?, ?, ?)",
        (_token_hash(token), user_id, now.isoformat(), (now + timedelta(days=days)).isoformat()))
    return token


def user_for_session(conn: sqlite3.Connection, token: Optional[str]) -> Optional[sqlite3.Row]:
    if not token:
        return None
    row = conn.execute(
        "SELECT u.*, s.expires_at AS session_expires FROM sessions s JOIN users u ON u.id = s.user_id"
        " WHERE s.token_hash = ?", (_token_hash(token),)).fetchone()
    if row is None:
        return None
    if datetime.fromisoformat(row["session_expires"]) <= datetime.now(timezone.utc):
        delete_session(conn, token)
        return None
    return row


def delete_session(conn: sqlite3.Connection, token: Optional[str]) -> None:
    if token:
        conn.execute("DELETE FROM sessions WHERE token_hash = ?", (_token_hash(token),))


# ---------- შესვლის მცდელობების ლიმიტი (პაროლის მიგნების წინააღმდეგ) ----------

class LoginThrottle:
    def __init__(self, max_failures: int = 8, window_seconds: int = 15 * 60):
        self.max_failures = max_failures
        self.window = window_seconds
        self._failures: Dict[str, List[float]] = {}

    def _recent(self, key: str) -> List[float]:
        cutoff = time.monotonic() - self.window
        recent = [t for t in self._failures.get(key, []) if t > cutoff]
        self._failures[key] = recent
        return recent

    def is_blocked(self, key: str) -> bool:
        return len(self._recent(key)) >= self.max_failures

    def record_failure(self, key: str) -> None:
        self._recent(key).append(time.monotonic())

    def reset(self, key: str) -> None:
        self._failures.pop(key, None)

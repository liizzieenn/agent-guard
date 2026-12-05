"""მომხმარებლები: რეგისტრაცია, შესვლა, სესია, ანგარიშის წაშლა. Streamlit-ს არ იცნობს (ტესტდება პირდაპირ).

- პაროლი: scrypt (hashlib, მარილით), ბაზაში მხოლოდ ჰეში. შედარება hmac.compare_digest-ით.
- სესია: შემთხვევითი token ბრაუზერის cookie-შია (ag_session), ბაზაში მხოლოდ მისი sha256. ვადა SESSION_DAYS.
- ანგარიშის წაშლა შლის მის საუბრებს, მანდატების ასლებს და სესიებს (ON DELETE CASCADE).
"""
import base64
import hashlib
import hmac
import re
import secrets
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from ui import db

SESSION_DAYS = 30
MIN_PASSWORD = 8
SCRYPT = {"n": 2**14, "r": 8, "p": 1}
EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class AuthError(ValueError):
    """მომხმარებლისთვის გასაგები ქართული შეტყობინებით."""


@dataclass(frozen=True)
class User:
    id: str
    name: str
    email: str
    created_at: str


# ---------- პაროლი ----------

def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, **SCRYPT)
    b64 = lambda b: base64.b64encode(b).decode()
    return f"scrypt${SCRYPT['n']}${SCRYPT['r']}${SCRYPT['p']}${b64(salt)}${b64(digest)}"


def check_password(password: str, stored: str) -> bool:
    try:
        _, n, r, p, salt, digest = stored.split("$")
        got = hashlib.scrypt(password.encode(), salt=base64.b64decode(salt), n=int(n), r=int(r), p=int(p))
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(got, base64.b64decode(digest))


def _user(row) -> User:
    return User(id=row["id"], name=row["name"], email=row["email"], created_at=row["created_at"])


# ---------- რეგისტრაცია და შესვლა ----------

def register(name: str, email: str, password: str) -> User:
    name, email = name.strip(), email.strip().lower()
    if len(name) < 2:
        raise AuthError("სახელი მინიმუმ 2 ასო უნდა იყოს.")
    if not EMAIL.match(email):
        raise AuthError("ელფოსტის მისამართი არასწორია.")
    if len(password) < MIN_PASSWORD:
        raise AuthError(f"პაროლი მინიმუმ {MIN_PASSWORD} სიმბოლო უნდა იყოს.")
    user = User(id="u_" + secrets.token_hex(8), name=name, email=email, created_at=db.now())
    with db.connect() as conn:
        if conn.execute("SELECT 1 FROM users WHERE email = ?", (email,)).fetchone():
            raise AuthError("ამ ელფოსტით ანგარიში უკვე არსებობს. შედით სისტემაში.")
        conn.execute("INSERT INTO users (id, name, email, password_hash, created_at) VALUES (?, ?, ?, ?, ?)",
                     (user.id, user.name, user.email, hash_password(password), user.created_at))
    return user


def login(email: str, password: str) -> User:
    with db.connect() as conn:
        row = conn.execute("SELECT * FROM users WHERE email = ?", (email.strip().lower(),)).fetchone()
    if row is None or not check_password(password, row["password_hash"]):
        raise AuthError("ელფოსტა ან პაროლი არასწორია.")  # არ ვამბობთ, რომელი: ანგარიშების მოსინჯვა რომ არ შეიძლებოდეს
    return _user(row)


# ---------- სესია (cookie) ----------

def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def start_session(user_id: str) -> str:
    """ახალი token ბრაუზერისთვის. ბაზაში მისი ჰეში და ვადა."""
    token = secrets.token_urlsafe(32)
    now = datetime.now(UTC)
    with db.connect() as conn:
        conn.execute("INSERT INTO sessions (token_hash, user_id, created_at, expires_at) VALUES (?, ?, ?, ?)",
                     (_token_hash(token), user_id, now.isoformat(timespec="seconds"),
                      (now + timedelta(days=SESSION_DAYS)).isoformat(timespec="seconds")))
    return token


def user_for_token(token: str | None) -> User | None:
    if not token:
        return None
    with db.connect() as conn:
        row = conn.execute("SELECT u.*, s.expires_at FROM sessions s JOIN users u ON u.id = s.user_id "
                           "WHERE s.token_hash = ?", (_token_hash(token),)).fetchone()
    if row is None or row["expires_at"] <= db.now():
        return None
    return _user(row)


def end_session(token: str | None) -> None:
    if token:
        with db.connect() as conn:
            conn.execute("DELETE FROM sessions WHERE token_hash = ?", (_token_hash(token),))


# ---------- ანგარიში ----------

def rename(user_id: str, name: str) -> None:
    if len(name.strip()) < 2:
        raise AuthError("სახელი მინიმუმ 2 ასო უნდა იყოს.")
    with db.connect() as conn:
        conn.execute("UPDATE users SET name = ? WHERE id = ?", (name.strip(), user_id))


def delete_account(user_id: str, password: str) -> None:
    """ანგარიში და მისი ყველა მონაცემი. პაროლი საჭიროა, რომ შემთხვევით ან სხვამ არ წაშალოს."""
    with db.connect() as conn:
        row = conn.execute("SELECT password_hash FROM users WHERE id = ?", (user_id,)).fetchone()
        if row is None or not check_password(password, row["password_hash"]):
            raise AuthError("პაროლი არასწორია.")
        conn.execute("DELETE FROM users WHERE id = ?", (user_id,))

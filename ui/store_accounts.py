"""მომხმარებლის ანგარიშები ნამდვილ მაღაზიებში (common/merchants.py needs_account=True, მაგ. „ყველაფერი").

მომხმარებელი მაღაზიაში თვითონ რეგისტრირდება, ჩვენთან კი „ანგარიშის" გვერდზე აკავშირებს: ლოგინი და პაროლი
მხოლოდ ერთხელ გადის მაღაზიის /api/auth/login-ზე. ვინახავთ მხოლოდ მაღაზიის სესიის ტოკენს, დაშიფრულს (Fernet).
პაროლი არსად ინახება. ტოკენს აგენტის კოდი იყენებს (ფასი, შეკვეთა), LLM მას ვერასოდეს ხედავს.

გასაღები: AG_SECRET_KEY (Fernet key) ან, თუ არ არის, ფაილი ბაზის გვერდით (data/store_accounts.key, gitignore-შია).
ცხრილი: store_accounts (ui/db.py).
"""
import os
import re
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

import httpx
from cryptography.fernet import Fernet, InvalidToken

from common.merchants import MERCHANTS, merchant_name, needs_account, public_site_url, site_url
from ui import db

SESSION_COOKIE = "store_session"  # my-store/server/security.py


class StoreAccountError(Exception):
    """მომხმარებლისთვის საჩვენებელი ტექსტი."""


@dataclass
class Linked:
    merchant_id: str
    name_ka: str
    label: str
    linked_at: str


def account_stores() -> list[str]:
    """მაღაზიები, სადაც ყიდვას მომხმარებლის ანგარიში სჭირდება."""
    return [m for m in MERCHANTS if needs_account(m)]


def site_client(merchant_id: str) -> httpx.Client:
    """მაღაზიის საიტის კლიენტი (ტესტებში იცვლება TestClient-ით)."""
    return httpx.Client(base_url=site_url(merchant_id), timeout=10.0)


def _key_file() -> Path:
    return db.path().parent / "store_accounts.key"


def _fernet() -> Fernet:
    key = os.getenv("AG_SECRET_KEY")
    if not key:
        f = _key_file()
        if not f.exists():
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_bytes(Fernet.generate_key())
            f.chmod(0o600)
        key = f.read_text().strip()
    return Fernet(key)


def _mask(identifier: str) -> str:
    s = identifier.strip()
    if "@" in s:
        name, _, domain = s.partition("@")
        return f"{name[:1]}***@{domain}"
    digits = "".join(ch for ch in s if ch.isdigit())
    return f"***{digits[-3:]}" if digits else "***"


def link(user_id: str, merchant_id: str, identifier: str, password: str) -> Linked:
    """მაღაზიაში შესვლა მომხმარებლის მონაცემებით → ტოკენი (დაშიფრული) ბაზაში. პაროლი აქვე ქრება."""
    if merchant_id not in account_stores():
        raise StoreAccountError("ამ მაღაზიას ანგარიშის დაკავშირება არ სჭირდება.")
    if not identifier.strip() or not password:
        raise StoreAccountError("შეიყვანეთ მაღაზიის ელფოსტა ან ტელეფონი და პაროლი.")
    try:
        with site_client(merchant_id) as c:
            r = c.post("/api/auth/login", json={"identifier": identifier.strip(), "password": password})
    except httpx.HTTPError:
        raise StoreAccountError(f"„{merchant_name(merchant_id)}“ არ პასუხობს. სცადეთ ცოტა ხანში.") from None
    if r.status_code in (401, 422):
        raise StoreAccountError("მაღაზიამ ლოგინი ან პაროლი არ მიიღო. შეამოწმეთ ან ჯერ დარეგისტრირდით მაღაზიის საიტზე.")
    if r.status_code == 429:
        raise StoreAccountError("მაღაზიამ ბევრი ცდის გამო შესვლა დროებით შეზღუდა. სცადეთ 15 წუთში.")
    token = r.cookies.get(SESSION_COOKIE)
    if r.status_code != 200 or not token:
        raise StoreAccountError("მაღაზიაში შესვლა ვერ მოხერხდა.")
    name = (r.json().get("user") or {}).get("name") or ""
    label = f"{name} · {_mask(identifier)}" if name else _mask(identifier)
    return _save(user_id, merchant_id, token, label, browser_link=False)


def _save(user_id: str, merchant_id: str, token: str, label: str, *, browser_link: bool) -> Linked:
    now = db.now()
    with db.connect() as conn:
        conn.execute("INSERT INTO store_accounts (user_id, merchant_id, token_enc, label, linked_at, browser_link) "
                     "VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT(user_id, merchant_id) DO UPDATE SET "
                     "token_enc = excluded.token_enc, label = excluded.label, linked_at = excluded.linked_at, "
                     "browser_link = excluded.browser_link",
                     (user_id, merchant_id, _fernet().encrypt(token.encode()).decode(), label, now, int(browser_link)))
    return Linked(merchant_id, merchant_name(merchant_id), label, now)


def merchant_login_url(merchant_id: str) -> str:
    return public_site_url(merchant_id).rstrip("/") + "/account.html"


def behind_public_proxy() -> bool:
    """Cloudflare-ის კონტეინერი: PUBLIC_HOST-ს Worker აწვდის (ლოკალურად ცარიელია)."""
    return bool(os.environ.get("PUBLIC_HOST", "").strip())


def connect_browser_session(user_id: str, merchant_id: str, host: str, token: str | None) -> Linked:
    """After explicit consent, verify the merchant's existing same-host local login."""
    if merchant_id not in account_stores():
        raise StoreAccountError("ამ მაღაზიასთან ანგარიშის დაკავშირება არ არის საჭირო.")
    target = urlsplit(site_url(merchant_id))
    try:
        browser_host = urlsplit("//" + host).hostname
    except ValueError:
        browser_host = None
    # Cloudflare: Agent Guard და მაღაზია ერთ საჯარო ჰოსტზეა (/ და /yvelaferi), PUBLIC_HOST-ს Worker აწვდის
    public_host = os.environ.get("PUBLIC_HOST", "").strip().lower()
    same_public = bool(public_host) and browser_host == urlsplit("//" + public_host).hostname
    if target.hostname not in {"127.0.0.1", "localhost"} or not (browser_host == target.hostname or same_public):
        raise StoreAccountError("მაღაზია და Agent Guard ერთი ადგილობრივი მისამართიდან გახსენით.")
    if not token or not re.fullmatch(r"[A-Za-z0-9_-]{20,256}", token):
        raise StoreAccountError("ჯერ შედით მაღაზიის საიტზე. შემდეგ დაბრუნდით და განაახლეთ ეს გვერდი.")
    try:
        with site_client(merchant_id) as client:
            response = client.get("/api/auth/me", headers={"Cookie": f"{SESSION_COOKIE}={token}"})
            response.raise_for_status()
            account = response.json().get("user")
    except (httpx.HTTPError, ValueError, AttributeError):
        raise StoreAccountError("მაღაზიამ შესვლა ვერ დაადასტურა. სცადეთ ცოტა ხანში.") from None
    if not isinstance(account, dict):
        raise StoreAccountError("მაღაზიაში შესვლა ვერ დადასტურდა. შედით ხელახლა და განაახლეთ ეს გვერდი.")
    # Do not persist the merchant's other profile data or last delivery address.
    return _save(user_id, merchant_id, token, str(account.get("name") or "მაღაზიის ანგარიში"), browser_link=True)


def for_user(user_id: str) -> list[Linked]:
    with db.connect() as conn:
        rows = conn.execute("SELECT merchant_id, label, linked_at FROM store_accounts WHERE user_id = ? "
                            "ORDER BY merchant_id", (user_id,)).fetchall()
    return [Linked(r["merchant_id"], merchant_name(r["merchant_id"]), r["label"], r["linked_at"]) for r in rows]


def tokens(user_id: str) -> dict[str, str]:
    """merchant_id → მაღაზიის სესია (გაშიფრული), მხოლოდ მეხსიერებისთვის (Session.store_accounts)."""
    with db.connect() as conn:
        rows = conn.execute("SELECT merchant_id, token_enc FROM store_accounts WHERE user_id = ?",
                            (user_id,)).fetchall()
    out = {}
    f = _fernet()
    for r in rows:
        try:
            out[r["merchant_id"]] = f.decrypt(r["token_enc"].encode()).decode()
        except InvalidToken:  # გასაღები შეიცვალა: ხელახლა დაკავშირება სჭირდება
            continue
    return out


def unlink(user_id: str, merchant_id: str) -> bool:
    """კავშირის გაწყვეტა: მაღაზიის სესიაც იხურება (თუ მაღაზია პასუხობს) და ტოკენი იშლება."""
    with db.connect() as conn:
        row = conn.execute("SELECT browser_link FROM store_accounts WHERE user_id = ? AND merchant_id = ?",
                           (user_id, merchant_id)).fetchone()
    token = tokens(user_id).get(merchant_id) if row is not None and not row["browser_link"] else None
    if token:
        try:
            with site_client(merchant_id) as c:
                c.post("/api/auth/logout", headers={"Cookie": f"{SESSION_COOKIE}={token}"})
        except httpx.HTTPError:
            pass
    with db.connect() as conn:
        return conn.execute("DELETE FROM store_accounts WHERE user_id = ? AND merchant_id = ?",
                            (user_id, merchant_id)).rowcount > 0

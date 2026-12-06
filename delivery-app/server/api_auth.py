"""რეგისტრაცია, შესვლა, გასვლა."""
import re

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field

from server.db import Database, now
from server.deps import Settings, current_user, db, settings
from server.security import (
    SESSION_COOKIE,
    hash_password,
    new_token,
    token_hash,
    verify_password,
)

router = APIRouter(prefix="/api/auth")


class RegisterIn(BaseModel):
    name: str = Field(min_length=2, max_length=60)
    identifier: str = Field(min_length=5, max_length=120)   # ელფოსტა ან ტელეფონი
    password: str = Field(min_length=8, max_length=200)


class LoginIn(BaseModel):
    identifier: str = Field(max_length=120)
    password: str = Field(max_length=200)


def _norm(identifier: str) -> str:
    s = identifier.strip().lower()
    if "@" in s:
        if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", s):
            raise HTTPException(422, "ელფოსტა არასწორია.")
        return s
    digits = re.sub(r"\D", "", s)
    if len(digits) == 9:
        digits = "995" + digits
    if not re.fullmatch(r"9955\d{8}", digits):
        raise HTTPException(422, "ტელეფონი ჩაწერეთ ასე: 5XX XXX XXX.")
    return "+" + digits


def _start_session(resp: Response, database: Database, user_id: int, cfg: Settings) -> None:
    token = new_token()
    with database.connect() as c:
        c.execute("INSERT INTO sessions (token_hash, user_id, created_at) VALUES (?, ?, ?)",
                  (token_hash(token), user_id, now()))
    resp.set_cookie(SESSION_COOKIE, token, httponly=True, samesite="lax", secure=cfg.secure_cookies,
                    max_age=30 * 24 * 3600, path="/")


@router.post("/register")
def register(body: RegisterIn, resp: Response, database: Database = Depends(db), cfg: Settings = Depends(settings)):
    ident = _norm(body.identifier)
    is_admin = int(bool(cfg.admin_identifier) and ident == _norm(cfg.admin_identifier))
    with database.connect() as c:
        if c.execute("SELECT 1 FROM users WHERE identifier = ?", (ident,)).fetchone():
            raise HTTPException(409, "ასეთი ანგარიში უკვე არსებობს. შედით.")
        uid = c.execute("INSERT INTO users (name, identifier, password_hash, is_admin, created_at) "
                        "VALUES (?, ?, ?, ?, ?)",
                        (body.name.strip(), ident, hash_password(body.password), is_admin, now())).lastrowid
    assert uid is not None
    _start_session(resp, database, uid, cfg)
    return {"user": {"id": uid, "name": body.name.strip(), "is_admin": bool(is_admin)}}


@router.post("/login")
def login(body: LoginIn, resp: Response, database: Database = Depends(db), cfg: Settings = Depends(settings)):
    try:
        ident = _norm(body.identifier)
    except HTTPException:
        raise HTTPException(401, "ლოგინი ან პაროლი არასწორია.") from None
    with database.connect() as c:
        row = c.execute("SELECT id, name, password_hash, is_admin FROM users WHERE identifier = ?",
                        (ident,)).fetchone()
    if not row or not verify_password(body.password, row["password_hash"]):
        raise HTTPException(401, "ლოგინი ან პაროლი არასწორია.")
    _start_session(resp, database, row["id"], cfg)
    return {"user": {"id": row["id"], "name": row["name"], "is_admin": bool(row["is_admin"])}}


@router.post("/logout")
def logout(request: Request, resp: Response, database: Database = Depends(db)):
    token = request.cookies.get(SESSION_COOKIE)
    if token:
        with database.connect() as c:
            c.execute("DELETE FROM sessions WHERE token_hash = ?", (token_hash(token),))
    resp.delete_cookie(SESSION_COOKIE, path="/")
    return {"ok": True}


@router.get("/me")
def me(user: dict = Depends(current_user)):
    return {"user": {"id": user["id"], "name": user["name"], "is_admin": bool(user["is_admin"])}}

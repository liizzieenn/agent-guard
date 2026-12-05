"""რეგისტრაცია და შესვლა ელფოსტით ან ტელეფონის ნომრით."""
from __future__ import annotations

import sqlite3
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field

from .db import now_iso, transaction
from .deps import current_user, get_db, public_user
from .security import (SESSION_COOKIE, classify_identifier, create_session, delete_session, hash_password,
                       verify_password)

router = APIRouter(prefix="/api/auth", tags=["auth"])


class RegisterBody(BaseModel):
    name: str = Field(min_length=2, max_length=80)
    identifier: str = Field(min_length=3, max_length=254, description="ელფოსტა ან ტელეფონი")
    password: str = Field(min_length=8, max_length=128)


class LoginBody(BaseModel):
    identifier: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=1, max_length=128)


def _set_session_cookie(request: Request, response: Response, token: str) -> None:
    settings = request.app.state.settings
    response.set_cookie(SESSION_COOKIE, token, max_age=settings.session_days * 86400, httponly=True,
                        samesite="lax", secure=settings.cookie_secure, path="/")


def last_address(db: sqlite3.Connection, user_id: int) -> Optional[dict]:
    row = db.execute(
        "SELECT customer_name, phone, city, street, house_number, address_details, door_code, lat, lng"
        " FROM orders WHERE user_id = ? ORDER BY id DESC LIMIT 1", (user_id,)).fetchone()
    return dict(row) if row else None


@router.post("/register")
def register(body: RegisterBody, request: Request, response: Response, db: sqlite3.Connection = Depends(get_db)):
    kind, value = classify_identifier(body.identifier)
    if kind is None:
        raise HTTPException(422, "შეიყვანე სწორი ელფოსტა ან მობილურის ნომერი (მაგ. 555 12 34 56).")
    if body.password.strip() != body.password or len(set(body.password)) < 4:
        raise HTTPException(422, "პაროლი ძალიან მარტივია.")
    with transaction(db):
        if db.execute(f"SELECT 1 FROM users WHERE {kind} = ?", (value,)).fetchone():
            label = "ელფოსტით" if kind == "email" else "ნომრით"
            raise HTTPException(409, f"ამ {label} ანგარიში უკვე არსებობს. შედი ანგარიშზე.")
        user_id = db.execute(
            f"INSERT INTO users (name, {kind}, password_hash, created_at) VALUES (?, ?, ?, ?)",
            (body.name.strip(), value, hash_password(body.password), now_iso())).lastrowid
        token = create_session(db, user_id, request.app.state.settings.session_days)
    _set_session_cookie(request, response, token)
    user = db.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
    return {"user": public_user(user), "last_address": None}


@router.post("/login")
def login(body: LoginBody, request: Request, response: Response, db: sqlite3.Connection = Depends(get_db)):
    kind, value = classify_identifier(body.identifier)
    throttle = request.app.state.login_throttle
    throttle_key = value or body.identifier.strip().lower()
    if throttle.is_blocked(throttle_key):
        raise HTTPException(429, "ძალიან ბევრი წარუმატებელი ცდა. სცადე 15 წუთში.")
    user = db.execute(f"SELECT * FROM users WHERE {kind} = ?", (value,)).fetchone() if kind else None
    if user is None or not verify_password(body.password, user["password_hash"]):
        throttle.record_failure(throttle_key)
        raise HTTPException(401, "ელფოსტა/ნომერი ან პაროლი არასწორია.")
    throttle.reset(throttle_key)
    token = create_session(db, user["id"], request.app.state.settings.session_days)
    _set_session_cookie(request, response, token)
    return {"user": public_user(user), "last_address": last_address(db, user["id"])}


@router.post("/logout")
def logout(request: Request, response: Response, db: sqlite3.Connection = Depends(get_db)):
    delete_session(db, request.cookies.get(SESSION_COOKIE))
    response.delete_cookie(SESSION_COOKIE, path="/")
    return {"ok": True}


@router.get("/me")
def me(user=Depends(current_user), db: sqlite3.Connection = Depends(get_db)):
    if user is None:
        return {"user": None, "last_address": None}
    return {"user": public_user(user), "last_address": last_address(db, user["id"])}

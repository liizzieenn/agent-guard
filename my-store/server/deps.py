"""FastAPI-ის საერთო დამოკიდებულებები: ბაზის კავშირი და მიმდინარე მომხმარებელი."""
from __future__ import annotations

import sqlite3
from typing import Iterator, Optional

from fastapi import Depends, HTTPException, Request

from .db import connect
from .security import SESSION_COOKIE, user_for_session


def get_db(request: Request) -> Iterator[sqlite3.Connection]:
    conn = connect(request.app.state.settings.database_path)
    try:
        yield conn
    finally:
        conn.close()


def current_user(request: Request, db: sqlite3.Connection = Depends(get_db)) -> Optional[sqlite3.Row]:
    return user_for_session(db, request.cookies.get(SESSION_COOKIE))


def require_user(user: Optional[sqlite3.Row] = Depends(current_user)) -> sqlite3.Row:
    if user is None:
        raise HTTPException(401, "გთხოვ, შედი ანგარიშზე.")
    return user


def require_admin(user: sqlite3.Row = Depends(require_user)) -> sqlite3.Row:
    if user["role"] != "admin":
        raise HTTPException(403, "ეს გვერდი მხოლოდ ადმინისთვისაა.")
    return user


def public_user(user: sqlite3.Row) -> dict:
    return {"id": user["id"], "name": user["name"], "email": user["email"], "phone": user["phone"],
            "role": user["role"], "created_at": user["created_at"]}

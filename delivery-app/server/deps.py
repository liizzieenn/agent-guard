"""საერთო დამოკიდებულებები: ბაზა, პარამეტრები, მიმდინარე მომხმარებელი."""
from dataclasses import dataclass

from fastapi import Depends, HTTPException, Request

from server.db import Database
from server.security import SESSION_COOKIE, token_hash


@dataclass
class Settings:
    db_path: str = "data/chqara.sqlite3"
    step_seconds: int = 20          # სტატუსის ავტომატური ცვლილება (დემო)
    admin_identifier: str = ""      # ამ ელფოსტით/ტელეფონით დარეგისტრირებული ადმინი ხდება
    secure_cookies: bool = False


def db(request: Request) -> Database:
    return request.app.state.db


def settings(request: Request) -> Settings:
    return request.app.state.settings


def current_user(request: Request, database: Database = Depends(db)) -> dict:
    token = request.cookies.get(SESSION_COOKIE)
    if not token:
        raise HTTPException(401, "შედით ანგარიშზე.")
    with database.connect() as c:
        row = c.execute("SELECT u.id, u.name, u.identifier, u.is_admin FROM sessions s JOIN users u "
                        "ON u.id = s.user_id WHERE s.token_hash = ?", (token_hash(token),)).fetchone()
    if not row:
        raise HTTPException(401, "სესია ამოიწურა. შედით ხელახლა.")
    return dict(row)


def admin_user(user: dict = Depends(current_user)) -> dict:
    if not user["is_admin"]:
        raise HTTPException(403, "მხოლოდ ადმინისთვის.")
    return user

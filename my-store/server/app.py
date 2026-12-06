"""მაღაზიის სერვერი. გაშვება (my-store საქაღალდიდან):

    .venv/bin/python -m uvicorn server.app:create_app --factory --reload

API მისამართები /api-ზეა, გვერდები (yvelaferi.html, account.html, admin.html) ამავე სერვერიდან იხსნება.
"""
from __future__ import annotations

import logging
import threading
from contextlib import asynccontextmanager
from typing import Optional
from urllib.parse import urlsplit

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from . import api_admin, api_auth, api_payments, api_shop, api_subscription
from .config import STORE_DIR, Settings, load_settings
from .db import connect, init_db, now_iso
from .membership import run_renewals
from .payments import build_provider
from .solana_pay import StoreSolana
from .security import LoginThrottle, hash_password, verify_password

PAGES = ("yvelaferi.html", "account.html", "admin.html", "payment-result.html")
RENEWAL_INTERVAL_SECONDS = 3600

log = logging.getLogger("store")


def _renewal_loop(app: FastAPI, stop: threading.Event) -> None:
    """გამოწერების ავტომატური განახლება: გაშვებისას და მერე საათში ერთხელ."""
    while not stop.wait(5 if not getattr(app.state, "renewals_ran", False) else RENEWAL_INTERVAL_SECONDS):
        app.state.renewals_ran = True
        conn = connect(app.state.settings.database_path)
        try:
            summary = run_renewals(conn, app.state.payment_provider)
            if any(summary.values()):
                log.info("გამოწერები: %s", summary)
        except Exception:  # ფონური პროცესი არ უნდა გაჩერდეს ერთი შეცდომის გამო
            log.exception("გამოწერების განახლება ვერ მოხერხდა")
        finally:
            conn.close()


@asynccontextmanager
async def lifespan(app: FastAPI):
    # TestClient-ში (with-ის გარეშე) ეს არ ეშვება, ამიტომ ტესტებში ფონური პროცესი არ ერევა
    stop = threading.Event()
    thread = threading.Thread(target=_renewal_loop, args=(app, stop), name="renewals", daemon=True)
    thread.start()
    yield
    stop.set()


def ensure_admin(settings: Settings) -> None:
    """.env-ში მითითებული ადმინი: თუ არ არსებობს, იქმნება; თუ არსებობს, ადმინის როლს იღებს."""
    if not (settings.admin_email and settings.admin_password):
        return
    conn = connect(settings.database_path)
    try:
        row = conn.execute("SELECT id, password_hash FROM users WHERE email = ?", (settings.admin_email,)).fetchone()
        if row:
            conn.execute("UPDATE users SET role = 'admin' WHERE id = ?", (row["id"],))
            if not verify_password(settings.admin_password, row["password_hash"]):
                # .env-ში პაროლი შეიცვალა: ვანახლებთ და ძველ სესიებს ვშლით
                conn.execute("UPDATE users SET password_hash = ? WHERE id = ?",
                             (hash_password(settings.admin_password), row["id"]))
                conn.execute("DELETE FROM sessions WHERE user_id = ?", (row["id"],))
        else:
            conn.execute("INSERT INTO users (name, email, password_hash, role, created_at) VALUES (?, ?, ?, 'admin', ?)",
                         (settings.admin_name, settings.admin_email, hash_password(settings.admin_password), now_iso()))
    finally:
        conn.close()


def create_app(settings: Optional[Settings] = None, payment_provider=None, solana=None) -> FastAPI:
    settings = settings or load_settings()
    init_db(settings.database_path)
    ensure_admin(settings)
    settings.uploads_dir.mkdir(parents=True, exist_ok=True)

    app = FastAPI(title="ყველაფერი – მაღაზია", docs_url="/api/docs", openapi_url="/api/openapi.json",
                  lifespan=lifespan)
    app.state.settings = settings
    app.state.payment_provider = payment_provider or build_provider(settings)
    app.state.login_throttle = LoginThrottle()
    # Solana devnet: მაღაზიის საფულე data/solana/-ში (გასაღები იქმნება პირველ გამოყენებაზე)
    app.state.solana = solana or StoreSolana(settings.database_path.parent)

    @app.middleware("http")
    async def same_origin_writes(request: Request, call_next):
        """CSRF დაცვა: ცვლილების მოთხოვნები მხოლოდ ჩვენივე გვერდიდან. ბანკის callback-ს Origin არ აქვს."""
        origin = request.headers.get("origin")
        if request.method not in ("GET", "HEAD", "OPTIONS") and origin:
            own = f"{request.url.scheme}://{request.headers.get('host', '')}"
            public = "{0.scheme}://{0.netloc}".format(urlsplit(settings.public_url))
            if origin not in (own, public):
                return JSONResponse({"detail": "მოთხოვნა უცხო საიტიდან უარყოფილია."}, status_code=403)
        response = await call_next(request)
        if request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        return response

    @app.exception_handler(RequestValidationError)
    async def validation_error(_: Request, exc: RequestValidationError):
        # ჩვენი ქართული შეტყობინებები (ValueError model_validator-იდან) პირდაპირ ჩანს მომხმარებელთან
        first = exc.errors()[0] if exc.errors() else {}
        message = str(first.get("msg", "")).removeprefix("Value error, ")
        if not message or not any("Ⴀ" <= ch <= "ჿ" for ch in message):
            field = ".".join(str(part) for part in first.get("loc", [])[1:])
            message = f"შეამოწმე ველი: {field}" if field else "მონაცემები არასწორია."
        return JSONResponse({"detail": message}, status_code=422)

    app.include_router(api_auth.router)
    app.include_router(api_shop.router)
    app.include_router(api_subscription.router)
    app.include_router(api_payments.router)
    app.include_router(api_admin.router)

    @app.get("/api/{rest:path}", include_in_schema=False)
    def api_not_found(rest: str):
        raise HTTPException(404, "ასეთი მისამართი არ არსებობს.")

    # სტატიკური ფაილები: მხოლოდ საჯარო საქაღალდეები (server/, data/, .env გარედან არ ჩანს)
    for folder in ("css", "js", "images", "fonts"):
        app.mount(f"/{folder}", StaticFiles(directory=STORE_DIR / folder), name=folder)
    app.mount("/uploads", StaticFiles(directory=settings.uploads_dir), name="uploads")

    def page(name: str):
        return lambda: FileResponse(STORE_DIR / name, headers={"Cache-Control": "no-cache"})

    app.get("/", include_in_schema=False)(page("yvelaferi.html"))
    for name in PAGES:
        app.get(f"/{name}", include_in_schema=False)(page(name))
    return app

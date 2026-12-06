"""„ჩქარა“: საჭმლისა და პროდუქტების მიტანა + ტაქსის გამოძახება (დემო საიტი, ცალკე პროგრამა).

გაშვება (delivery-app/ ფოლდერიდან):
    python -m uvicorn server.app:create_app --factory --port 8012   (8001 Mandate-ს უკავია)

გარემოს ცვლადები:
    CHQARA_DB            ბაზის ფაილი (ნაგულისხმევად data/chqara.sqlite3)
    CHQARA_ADMIN         ამ ელფოსტით/ტელეფონით დარეგისტრირებული ადმინი ხდება
    CHQARA_STEP_SECONDS  სტატუსის ავტომატური ცვლილების ინტერვალი (ნაგულისხმევად 20)
"""
import os
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from server import api_admin, api_auth, api_food, api_taxi
from server.db import Database
from server.deps import Settings

WEB = Path(__file__).resolve().parent.parent / "web"
ROOT = Path(__file__).resolve().parent.parent


def settings_from_env() -> Settings:
    db_path = os.getenv("CHQARA_DB") or str(ROOT / "data" / "chqara.sqlite3")
    return Settings(db_path=db_path, admin_identifier=os.getenv("CHQARA_ADMIN", ""),
                    step_seconds=int(os.getenv("CHQARA_STEP_SECONDS", "20")))


def create_app(cfg: Settings | None = None) -> FastAPI:
    cfg = cfg or settings_from_env()
    app = FastAPI(title="ჩქარა", docs_url="/api/docs", openapi_url="/api/openapi.json")
    app.state.settings = cfg
    app.state.db = Database(cfg.db_path)
    for r in (api_auth.router, api_food.router, api_taxi.router, api_admin.router):
        app.include_router(r)

    @app.get("/api/health")
    def health():
        return {"ok": True}

    app.mount("/css", StaticFiles(directory=WEB / "css"), name="css")
    app.mount("/js", StaticFiles(directory=WEB / "js"), name="js")

    @app.get("/", include_in_schema=False)
    def index():
        return FileResponse(WEB / "index.html")

    @app.get("/admin", include_in_schema=False)
    def admin():
        return FileResponse(WEB / "admin.html")

    return app

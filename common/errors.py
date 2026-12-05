"""საერთო შეცდომის ფორმა (contracts/common_error.json) და FastAPI handler."""
from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse


class ServiceError(Exception):
    def __init__(self, code: str, message_ka: str, message_en: str, *, status: int = 400,
                 retryable: bool = False, trace_id: str | None = None, details: dict[str, Any] | None = None):
        super().__init__(message_en)
        self.code, self.message_ka, self.message_en = code, message_ka, message_en
        self.status, self.retryable, self.trace_id = status, retryable, trace_id
        self.details = details or {}

    def to_body(self) -> dict:
        return {"error": {"code": self.code, "message_ka": self.message_ka, "message_en": self.message_en,
                          "retryable": self.retryable, "trace_id": self.trace_id, "details": self.details}}


def install_error_handler(app: FastAPI) -> None:
    @app.exception_handler(ServiceError)
    async def _handle(_: Request, exc: ServiceError) -> JSONResponse:
        return JSONResponse(status_code=exc.status, content=exc.to_body())

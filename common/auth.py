"""მარტივი Bearer ტოკენები: ვინ შეიძლება გამოიძახოს endpoint.

- ადამიანის ქმედება (UI): `Authorization: Bearer <UI_TOKEN>` და `X-Actor: human`.
- სანდო სერვისი (adapter და სხვ.): `Authorization: Bearer <SERVICE_TOKEN>`.
LLM-ს არცერთი ტოკენი არ აქვს და არცერთი tool მათ არ აგზავნის.
"""
import hmac

from fastapi import Request

from common.errors import ServiceError


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def human_headers(token: str) -> dict[str, str]:
    return {**bearer(token), "X-Actor": "human"}


def require_token(request: Request, expected: str, who: str) -> None:
    got = request.headers.get("authorization", "")
    if not got.startswith("Bearer ") or not hmac.compare_digest(got[7:], expected):
        raise ServiceError("FORBIDDEN", f"ამ ქმედებას მხოლოდ {who} ასრულებს",
                           f"Only {who} may call this endpoint", status=403)

"""Audit log — სტაბი (პორტი 8004). SQLite hash-chain: hash = sha256(prev_hash + payload_hash + ...).

TODO: SQLite-ში ჩაწერა, GET /audit/events?trace_id=, GET /audit/verify (ჯაჭვის მთლიანობა).
"""
from fastapi import FastAPI

from common.clock import iso, utcnow
from common.crypto import sha256_hash

app = FastAPI(title="Agent Guard — Audit (stub)", version="0.0.1")
_events: list[dict] = []


@app.get("/health")
def health() -> dict:
    return {"ok": True, "service": "audit", "stub": True}


@app.post("/audit/events", status_code=201)
def add_event(ev: dict) -> dict:
    prev = _events[-1]["hash"] if _events else "sha256:" + "0" * 64
    rec = {"seq": len(_events) + 1, "at": iso(utcnow()), **ev, "payload_hash": sha256_hash(ev), "prev_hash": prev}
    rec["hash"] = sha256_hash(rec)
    _events.append(rec)
    return rec


@app.get("/audit/events")
def list_events(trace_id: str | None = None) -> list[dict]:
    return [e for e in _events if trace_id is None or e.get("trace_id") == trace_id]

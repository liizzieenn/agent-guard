"""Audit log (პორტი 8004): hash-chain ჟურნალი + ჯაჭვის თავის anchoring Solana devnet-ზე (SPL Memo).

ყოველი ჩანაწერი: hash = sha256(ჩანაწერი prev_hash-ითა და payload_hash-ით). ერთი ჩანაწერის შეცვლა ან წაშლა
ყველა მომდევნო hash-ს არღვევს.

Anchoring (PAYMENT_MODE=solana ან AUDIT_ANCHOR=solana): payment.captured / payment.refunded მოვლენის შემდეგ
operator საფულე devnet-ზე აგზავნის memo-ს `agentguard:v1:audit:<seq>:<hash>`. ასე ჟურნალის მდგომარეობა
კონკრეტულ მომენტში საჯაროდ და შეუცვლელად ფიქსირდება: ადმინსაც კი აღარ შეუძლია ისტორიის ჩუმად გადაწერა.

  POST /audit/events            ჩანაწერის დამატება
  GET  /audit/events?trace_id=  ჩანაწერები
  POST /audit/anchor            ჯაჭვის თავის anchoring ახლავე (ხელით)
  GET  /audit/anchors           anchor-ები explorer-ის ბმულებით
  GET  /audit/verify            ჯაჭვის ხელახლა დათვლა + თითო anchor-ის memo-ს შედარება devnet-თან
"""
from __future__ import annotations

import sys
import threading

from fastapi import BackgroundTasks, FastAPI

from common import config
from common.clock import iso, utcnow
from common.crypto import sha256_hash
from common.errors import ServiceError, install_error_handler

GENESIS = "sha256:" + "0" * 64
ANCHOR_EVENTS = {"payment.captured", "payment.refunded"}


def memo_text(seq: int, head: str) -> str:
    return f"agentguard:v1:audit:{seq}:{head}"


def record_hash(rec: dict) -> str:
    return sha256_hash({k: v for k, v in rec.items() if k != "hash"})


def verify_chain(events: list[dict]) -> tuple[bool, int | None]:
    """(valid, პირველი გატეხილი seq)."""
    prev = GENESIS
    for i, rec in enumerate(events, start=1):
        payload = {k: v for k, v in rec.items() if k not in ("seq", "at", "payload_hash", "prev_hash", "hash")}
        if rec.get("seq") != i or rec.get("prev_hash") != prev or rec.get("payload_hash") != sha256_hash(payload) \
                or rec.get("hash") != record_hash(rec):
            return False, i
        prev = rec["hash"]
    return True, None


def _anchor_enabled() -> bool:
    return "solana" in (config.env("AUDIT_ANCHOR", "").strip(), config.env("PAYMENT_MODE", "").strip())


def create_app(*, rpc=None, operator=None, anchor: bool | None = None) -> FastAPI:
    app = FastAPI(title="Agent Guard — Audit", version="0.2.0")
    install_error_handler(app)
    lock = threading.Lock()
    events: list[dict] = []
    anchors: list[dict] = []
    app.state.events, app.state.anchors = events, anchors
    enabled = _anchor_enabled() if anchor is None else anchor
    chain: dict = {"rpc": rpc, "operator": operator, "error": None}

    def solana():
        """(rpc, operator keypair) ან None. ზარმაცად იტვირთება, რომ solders-ის გარეშეც იმუშაოს."""
        if chain["rpc"] is None or chain["operator"] is None:
            try:
                from common import solana as sol
                chain["rpc"] = chain["rpc"] or sol.SolanaRpc()
                chain["operator"] = chain["operator"] or sol.load_keypair("operator")
            except (ImportError, ValueError) as exc:
                chain["error"] = str(exc)
                return None
            if chain["operator"] is None:
                chain["error"] = "operator key missing: python -m payment_adapter.solana_setup"
                return None
        return chain["rpc"], chain["operator"]

    def do_anchor() -> dict | None:
        from common.solana import SolanaError, explorer_tx
        with lock:
            if not events:
                return None
            seq, head = events[-1]["seq"], events[-1]["hash"]
            if anchors and anchors[-1]["seq"] == seq:
                return anchors[-1]
        sc = solana()
        if sc is None:
            return None
        rpc, op = sc
        try:
            sig = rpc.send(op, memo=memo_text(seq, head))
            status = rpc.wait(sig, 30.0)
        except SolanaError as exc:
            chain["error"] = str(exc)
            print(f"[audit] anchor failed: {exc}", file=sys.stderr)
            return None
        a = {"seq": seq, "head": head, "signature": sig, "status": status, "at": iso(utcnow()),
             "explorer_url": explorer_tx(sig), "operator": str(op.pubkey()), "memo": memo_text(seq, head)}
        with lock:
            anchors.append(a)
        return a

    @app.get("/health")
    def health() -> dict:
        return {"ok": True, "service": "audit", "events": len(events), "anchor": "solana-devnet" if enabled else None}

    @app.post("/audit/events", status_code=201)
    def add_event(ev: dict, bg: BackgroundTasks) -> dict:
        with lock:
            prev = events[-1]["hash"] if events else GENESIS
            rec = {"seq": len(events) + 1, "at": iso(utcnow()), **ev, "payload_hash": sha256_hash(ev),
                   "prev_hash": prev}
            rec["hash"] = record_hash(rec)
            events.append(rec)
        if enabled and ev.get("event") in ANCHOR_EVENTS:
            bg.add_task(do_anchor)
        return rec

    @app.get("/audit/events")
    def list_events(trace_id: str | None = None) -> list[dict]:
        return [e for e in events if trace_id is None or e.get("trace_id") == trace_id]

    @app.post("/audit/anchor")
    def anchor_now() -> dict:
        a = do_anchor()
        if a is None:
            raise ServiceError("ANCHOR_UNAVAILABLE", "ჯაჭვის devnet-ზე ჩაწერა ვერ მოხერხდა",
                               chain["error"] or "no events", status=503)
        return a

    @app.get("/audit/anchors")
    def list_anchors() -> list[dict]:
        return list(anchors)

    @app.get("/audit/verify")
    def verify(onchain: bool = True) -> dict:
        with lock:
            snapshot, anchored = list(events), list(anchors)
        valid, broken = verify_chain(snapshot)
        by_seq = {e["seq"]: e["hash"] for e in snapshot}
        sc = solana() if onchain and anchored else None
        out = []
        for a in anchored:
            row = {**a, "matches_log": by_seq.get(a["seq"]) == a["head"], "onchain_memo_ok": None}
            if sc is not None:
                try:
                    row["onchain_memo_ok"] = memo_text(a["seq"], a["head"]) in sc[0].memos(a["signature"])
                except Exception as exc:  # noqa: BLE001 — RPC მიუწვდომელია: შედეგი უცნობია (None)
                    row["onchain_error"] = str(exc)
            out.append(row)
        ok = valid and all(r["matches_log"] and r["onchain_memo_ok"] is not False for r in out)
        return {"valid": ok, "chain_valid": valid, "broken_at_seq": broken, "events": len(snapshot),
                "head": snapshot[-1]["hash"] if snapshot else GENESIS, "anchors": out}

    return app


def __getattr__(name: str):
    if name == "app":
        return create_app()
    raise AttributeError(name)

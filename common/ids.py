"""ULID-ის სტილის ID-ები პრეფიქსით (im_, cm_, pm_, fd_, ha_, hd_, ord_, pay_, rf_, rr_, tr_)."""
import os
import time

_CROCKFORD = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"
PREFIXES = {"im", "cm", "pm", "fd", "ha", "hd", "ord", "pay", "rf", "rr", "tr"}


def ulid(now_ms: int | None = None) -> str:
    ts = int(time.time() * 1000) if now_ms is None else now_ms
    value = (ts << 80) | int.from_bytes(os.urandom(10), "big")
    out = []
    for _ in range(26):
        out.append(_CROCKFORD[value & 31])
        value >>= 5
    return "".join(reversed(out))


def new_id(prefix: str) -> str:
    if prefix not in PREFIXES:
        raise ValueError(f"unknown id prefix: {prefix}")
    return f"{prefix}_{ulid()}"

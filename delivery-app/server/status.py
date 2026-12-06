"""შეკვეთისა და მგზავრობის სტატუსები. დემოში სტატუსი დროთა განმავლობაში თავისით იცვლება
(auto=1), სანამ ადმინი ხელით არ შეცვლის (auto=0).

STEP_SECONDS: რამდენ წამში გადადის შემდეგ ეტაპზე (DELIVERY_STEP_SECONDS, ნაგულისხმევად 20).
"""
import sqlite3
from datetime import UTC, datetime, timedelta

FOOD_FLOW = ["accepted", "preparing", "on_the_way", "delivered"]
FOOD_CANCELLABLE = {"accepted"}
RIDE_FLOW = ["searching", "driver_assigned", "arriving", "in_ride", "completed"]
RIDE_CANCELLABLE = {"searching", "driver_assigned", "arriving"}

LABELS = {
    "accepted": "მიღებულია", "preparing": "მზადდება", "on_the_way": "კურიერი გზაშია",
    "delivered": "მიტანილია", "cancelled": "გაუქმებულია",
    "searching": "მძღოლს ვეძებთ", "driver_assigned": "მძღოლი ნაპოვნია", "arriving": "მძღოლი მოდის",
    "in_ride": "გზაში", "completed": "დასრულდა",
}


def _parse(ts: str) -> datetime:
    return datetime.fromisoformat(ts)


def advance(conn: sqlite3.Connection, table: str, row: sqlite3.Row, flow: list[str], step_seconds: int,
            on_enter=None) -> sqlite3.Row:
    """დრო თუ გავიდა, სტატუსს წინ წაწევს (რამდენიმე ეტაპითაც) და ბაზაში ჩაწერს."""
    status = row["status"]
    if not row["auto"] or status not in flow or status == flow[-1]:
        return row
    at = _parse(row["status_at"])
    now = datetime.now(UTC)
    moved = False
    while status != flow[-1] and now - at >= timedelta(seconds=step_seconds):
        status = flow[flow.index(status) + 1]
        at += timedelta(seconds=step_seconds)
        moved = True
        if on_enter:
            on_enter(conn, row["id"], status)
    if not moved:
        return row
    conn.execute(f"UPDATE {table} SET status = ?, status_at = ? WHERE id = ?",
                 (status, at.isoformat(timespec="seconds"), row["id"]))
    return conn.execute(f"SELECT * FROM {table} WHERE id = ?", (row["id"],)).fetchone()

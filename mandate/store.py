"""მანდატების საცავი. ჰაკათონისთვის მეხსიერებაშია; ინტერფეისი იძლევა SQLite-ზე გადასვლის საშუალებას."""
import threading
from typing import Literal

IntentState = Literal["pending_user", "active", "revoked", "consumed"]
CartState = Literal["pending_human", "signed", "rejected", "paid"]


class MemoryStore:
    def __init__(self) -> None:
        self._lock = threading.RLock()
        self.docs: dict[str, dict] = {}          # id -> მანდატის JSON (ხელმოწერილი ან არა)
        self.intent_state: dict[str, IntentState] = {}
        self.cart_state: dict[str, CartState] = {}
        self.payment_by_cart: dict[str, str] = {}  # cart_id -> pm_id

    @property
    def lock(self) -> threading.RLock:
        return self._lock

    def put(self, doc: dict) -> None:
        with self._lock:
            self.docs[doc["id"]] = doc

    def get(self, mandate_id: str) -> dict | None:
        return self.docs.get(mandate_id)

"""მანდატების საცავი. ჰაკათონისთვის მეხსიერებაშია; ინტერფეისი იძლევა SQLite-ზე გადასვლის საშუალებას.

docs-ში ინახება მხოლოდ ხელმოწერილი (უცვლელი) ნაწილი, state-ები ცალკეა.
"""
import threading


class MemoryStore:
    def __init__(self) -> None:
        self._lock = threading.RLock()
        self.docs: dict[str, dict] = {}            # id → მანდატის JSON state-ის გარეშე
        self.states: dict[str, dict] = {}          # id → {"status": ..., "updated_at": ..., ...}
        self.payment_by_cart: dict[str, str] = {}  # cart_id → pm_id
        self.used_decisions: dict[str, str] = {}   # firewall decision_id → pm_id (ერთჯერადობა)

    @property
    def lock(self) -> threading.RLock:
        return self._lock

    def put(self, doc: dict, state: dict | None = None) -> None:
        with self._lock:
            self.docs[doc["id"]] = {k: v for k, v in doc.items() if k != "state"}
            if state is not None:
                self.states[doc["id"]] = state

    def get(self, mandate_id: str) -> dict | None:
        return self.docs.get(mandate_id)

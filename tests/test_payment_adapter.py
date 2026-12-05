"""Payment adapter v0.2: ნამდვილი Mandate service, Firewall და MCP მაღაზიები + Mock/სკრიპტული პროვაიდერი.

ნაკადი: intent → approve → hold → quote → cart → pay (Firewall decide → Payment მანდატი → hold-იდან ჩამოჭრა).
"""
import asyncio
import copy
import hashlib
import json
from typing import cast

import httpx
import pytest
from fastapi.testclient import TestClient

import firewall.api as firewall_api
import payment_adapter.api as adapter_api
from agent.clients import Guard, Merchants
from firewall.api import MandateDocSource
from mandate.api import create_app as mandate_app
from mandate.ports import DecisionVerifier, HttpDecisionVerifier, McpQuoteSource
from mandate.service import MandateService
from merchants.server import build_server
from payment_adapter.providers import MockProvider, TbcSandboxProvider
from tests.conftest import INTENT_REQ

UI_TOKEN, SVC_TOKEN = "ui-t", "svc-t"
ADAPTER_KEYS = ("adapter-k1", b"adapter-test-key")


class ScriptedProvider(MockProvider):
    """Mock, სადაც hold-ისა და ჩამოჭრის შედეგი ცალ-ცალკე ირჩევა (ფასისგან დამოუკიდებლად)."""

    def __init__(self, hold: dict | None = None, capture: dict | None = None):
        super().__init__()
        self.hold_rule, self.capture_rule = hold, capture
        self.completions: list[int] = []

    def _with(self, rule, fn, amount, *args):
        if rule is None:
            return fn(*args)
        saved, self.rules = self.rules, {f"{amount % 100:02d}": rule}
        try:
            return fn(*args)
        finally:
            self.rules = saved

    def create(self, *, total_minor: int, **kw):
        return self._with(self.hold_rule, lambda: super(ScriptedProvider, self).create(total_minor=total_minor, **kw),
                          total_minor)

    def complete(self, pay_id: str, amount_minor: int):
        self.completions.append(amount_minor)
        return self._with(self.capture_rule, super().complete, amount_minor, pay_id, amount_minor)


DECLINE = {"status": "Failed", "resultCode": "decline_not_sufficient_funds"}
SILENT = {"status": "Succeeded", "callback": False}


class World:
    def __init__(self, provider=None, budget=25000, preauth_mode="intent", firewall_client=None, mandate_client=None):
        servers = {"store_a": build_server("store_a"), "store_b": build_server("store_b")}
        quotes = McpQuoteSource(servers)
        self.svc = MandateService("mandate-k1", b"k", quotes, decisions=cast(DecisionVerifier, None),
                                  preauth_mode=preauth_mode)
        self.mandate = TestClient(mandate_app(self.svc, ui_token=UI_TOKEN, service_token=SVC_TOKEN))
        self.fw = TestClient(firewall_api.create_app(source=MandateDocSource(self.mandate, quotes),
                                                     keys=("fw-k1", b"fw"), adapter=ADAPTER_KEYS,
                                                     audit=lambda e: None, ui_token=UI_TOKEN))
        self.svc.decisions = HttpDecisionVerifier(self.fw)
        self.provider = provider or ScriptedProvider()
        self.audit: list[dict] = []
        self.pay = TestClient(adapter_api.create_app(mandate_client or self.mandate, firewall_client or self.fw,
                                                     service_token=SVC_TOKEN, provider=self.provider,
                                                     audit=self.audit.append, keys=ADAPTER_KEYS))
        self.guard = Guard(self.mandate, self.fw, self.pay, ui_token=UI_TOKEN)
        self.merchants = Merchants(servers)
        self.budget = budget

    def status(self, mandate_id: str) -> str:
        return self.guard.get_mandate(mandate_id)["state"]["status"]

    def intent(self) -> dict:
        req = copy.deepcopy(INTENT_REQ)
        req["constraints"]["max_total"]["amount_minor"] = self.budget
        req["constraints"].pop("deliver_by")
        intent = self.guard.propose_intent(req)
        return self.guard.approve_intent(intent["id"])

    def hold(self, intent: dict) -> httpx.Response:
        return self.pay.post("/holds", json={"intent_id": intent["id"]})

    def cart(self, intent: dict) -> dict:
        q = asyncio.run(self.merchants.call("store_b", "create_quote", {
            "items": [{"sku": "B02", "quantity": 1, "size": "128"}], "city": "თბილისი"}))
        res = self.guard.create_cart(intent["id"], "store_b", q["quote_id"])
        assert res["status"] == "signed", res
        return res["cart"]

    def ready_cart(self) -> tuple[dict, dict]:
        intent = self.intent()
        if self.svc.preauth_mode == "intent":
            assert self.hold(intent).json()["status"] == "held"
        return intent, self.cart(intent)

    def pay_cart(self, cart: dict) -> dict:
        r = self.pay.post("/payments", json={"cart_id": cart["id"]})
        assert r.status_code == 201, r.text
        return r.json()


def err(r: httpx.Response) -> str:
    return r.json()["error"]["code"]


# --- ძირითადი სცენარი ---

def test_hold_then_capture():
    w = World()
    intent = w.intent()
    assert w.status(intent["id"]) == "awaiting_funds"
    h = w.hold(intent).json()
    assert h["status"] == "held" and h["amount"] == {"amount_minor": 30000, "currency": "GEL"}  # 250 × 1.2
    assert w.status(intent["id"]) == "active"
    cart = w.cart(intent)
    p = w.pay_cart(cart)
    assert p["status"] == "captured", p
    assert p["decision"]["verdict"] == "allow" and p["order_id"].startswith("ord_")
    assert p["provider"]["hold_id"] == h["hold_id"]
    assert w.provider.completions == [cart["total"]["amount_minor"]]  # ჩამოიჭრა კალათის თანხა, არა hold
    assert w.status(cart["id"]) == "paid" and w.status(intent["id"]) == "consumed"
    assert [e["event"] for e in w.audit] == ["payment.created", "payment.captured"]
    assert all("_" not in k[:1] for k in p)  # შიდა ველები არ ჩანს


def test_hold_is_idempotent():
    w = World()
    intent = w.intent()
    assert w.hold(intent).json()["hold_id"] == w.hold(intent).json()["hold_id"]
    assert len(w.provider.payments) == 1


def test_pay_is_idempotent_per_cart():
    w = World()
    _, cart = w.ready_cart()
    first, again = w.pay_cart(cart), w.pay_cart(cart)
    assert first["payment_id"] == again["payment_id"]
    assert w.provider.completions == [cart["total"]["amount_minor"]]


def test_hold_declined_marks_funding_failed():
    w = World(ScriptedProvider(hold=DECLINE))
    intent = w.intent()
    h = w.hold(intent).json()
    assert h["status"] == "failed" and h["decline"]["code"] == "decline_not_sufficient_funds"
    assert w.status(intent["id"]) == "funding_failed"


def test_hold_without_callback_resolved_by_polling():
    w = World(ScriptedProvider(hold=SILENT))
    intent = w.intent()
    assert w.hold(intent).json()["status"] == "pending_customer"
    assert w.status(intent["id"]) == "awaiting_funds"
    assert w.pay.get(f"/holds/{intent['id']}").json()["status"] == "held"
    assert w.status(intent["id"]) == "active"


def test_capture_declined():
    w = World(ScriptedProvider(capture=DECLINE))
    intent, cart = w.ready_cart()
    p = w.pay_cart(cart)
    assert p["status"] == "declined"
    assert p["decline"]["message_ka"] == "ბარათზე საკმარისი თანხა არ არის."
    assert w.status(cart["id"]) == "abandoned" and w.status(intent["id"]) == "active"
    assert w.fw.app.state.fw.declines[cart["id"]] == 1  # Firewall-მა ხელმოწერილი მოვლენა მიიღო


def test_capture_without_callback_then_poll_and_callback():
    w = World(ScriptedProvider(capture=SILENT))
    _, cart = w.ready_cart()
    p = w.pay_cart(cart)
    assert p["status"] == "capturing"
    # callback-ის body-ს არ ვენდობით: "Failed"-ს ვაიგნორებთ და ბანკს ვეკითხებით
    pay_id = p["provider"]["pay_id"]
    assert w.pay.post("/tbc/callback", json={"PaymentId": pay_id, "Status": "Failed"}).json() == {"ok": True}
    assert w.pay.get(f"/payments/{p['payment_id']}").json()["status"] == "captured"
    assert w.status(cart["id"]) == "paid"
    assert w.pay.post("/tbc/callback", json={"PaymentId": "unknown"}).status_code == 200


# --- Firewall ---

def test_ask_human_approve_and_reject():
    for choice, expected in (("approve", "captured"), ("reject", "rejected_by_human")):
        w = World(budget=23000)  # 249₾ კალათა, 230₾ ლიმიტი → 8% ზემოთ → ask_human
        _, cart = w.ready_cart()
        p = w.pay_cart(cart)
        assert p["status"] == "requires_human" and p["human_prompt"]["options"] == ["approve", "reject"]
        decision = w.guard.human_choice(p["decision"]["decision_id"], choice)
        res = w.guard.resume_payment(p["payment_id"], decision["decision_id"])
        assert res["status"] == expected, res


def test_resume_with_foreign_decision_rejected():
    w = World(budget=23000)
    _, cart = w.ready_cart()
    p = w.pay_cart(cart)
    r = w.pay.post(f"/payments/{p['payment_id']}/resume", json={"decision_id": p["decision"]["decision_id"]})
    assert r.status_code == 403 and err(r) == "DECISION_INVALID"  # თავდაპირველი ask_human, არა ადამიანის პასუხი


def test_firewall_down_blocks():
    def down(request):
        raise httpx.ConnectError("refused")

    w = World(firewall_client=httpx.Client(transport=httpx.MockTransport(down), base_url="http://fw"))
    _, cart = w.ready_cart()
    p = w.pay_cart(cart)
    assert p["status"] == "blocked" and p["decision"]["verdict"] == "block"
    assert w.provider.completions == []


def test_mandate_down_fails_closed():
    def down(request):
        raise httpx.ConnectError("refused")

    w = World()
    dead = httpx.Client(transport=httpx.MockTransport(down), base_url="http://m")
    pay = TestClient(adapter_api.create_app(dead, w.fw, service_token=SVC_TOKEN, provider=w.provider,
                                            audit=lambda e: None, keys=ADAPTER_KEYS))
    r = pay.post("/payments", json={"cart_id": "cm_x"})
    assert r.status_code == 503 and err(r) == "MANDATE_UNAVAILABLE"


# --- PREAUTH_MODE=cart ---

def test_cart_mode_preauth_then_capture():
    w = World(preauth_mode="cart")
    intent, cart = w.ready_cart()
    assert w.status(intent["id"]) == "active"  # hold არ სჭირდება
    p = w.pay_cart(cart)
    assert p["status"] == "captured" and p["provider"]["hold_id"] is None
    assert w.provider.completions == [cart["total"]["amount_minor"]]


def test_cart_mode_waits_for_customer():
    w = World(ScriptedProvider(hold=SILENT), preauth_mode="cart")
    _, cart = w.ready_cart()
    p = w.pay_cart(cart)
    assert p["status"] == "pending_customer"
    assert w.pay.get(f"/payments/{p['payment_id']}").json()["status"] == "captured"


# --- refund ---

def test_refund_flow():
    w = World()
    _, cart = w.ready_cart()
    p = w.pay_cart(cart)
    total = cart["total"]["amount_minor"]

    def refund(amount):
        return w.pay.post("/refunds", json={"payment_id": p["payment_id"],
                                            "amount": {"amount_minor": amount, "currency": "GEL"},
                                            "reason_code": "damaged"})

    first = refund(total - 1000)
    assert first.status_code == 200, first.text
    assert first.json()["status"] == "partially_refunded"
    over = refund(2000)
    assert over.status_code == 403 and err(over) == "REFUND_NOT_ALLOWED"
    last = refund(1000)
    assert last.json()["status"] == "refunded" and last.json()["refunded_total"]["amount_minor"] == total
    assert refund(1).status_code == 409


def test_refund_of_declined_payment_rejected():
    w = World(ScriptedProvider(capture=DECLINE))
    _, cart = w.ready_cart()
    p = w.pay_cart(cart)
    r = w.pay.post("/refunds", json={"payment_id": p["payment_id"], "amount": {"amount_minor": 100, "currency": "GEL"}})
    assert r.status_code == 409 and err(r) == "REFUND_NOT_ALLOWED"


# --- TBC sandbox კლიენტი (MockTransport) ---

def test_sandbox_provider_requests():
    seen = []

    def handler(req: httpx.Request) -> httpx.Response:
        seen.append((req.method, req.url.path))
        if req.url.path.endswith("/access-token"):
            return httpx.Response(200, json={"access_token": "tok", "expires_in": 3600})
        if req.method == "POST" and req.url.path == "/v1/tpay/payments":
            body = json.loads(req.content)
            assert body["amount"] == {"currency": "GEL", "total": 300.0, "subTotal": 300.0, "shipping": 0.0}
            assert body["preAuth"] is True and req.headers["Authorization"] == "Bearer tok"
            return httpx.Response(200, json={"payId": "p1", "status": "Created", "links": [
                {"uri": "https://tpay.example/approve/p1", "method": "REDIRECT", "rel": "approval_url"}]})
        if req.url.path.endswith("/completion"):
            assert json.loads(req.content) == {"amount": 249.0}
            return httpx.Response(200)
        return httpx.Response(200, json={"status": "Succeeded"})

    http = httpx.Client(transport=httpx.MockTransport(handler), base_url="https://test-api.tbcbank.ge")
    p = TbcSandboxProvider("https://test-api.tbcbank.ge", "k", "id", "secret", http=http)
    res = p.create(merchant_payment_id="hd_1", total_minor=30000, subtotal_minor=30000, shipping_minor=0,
                   currency="GEL", return_url="r", callback_url="c", expiration_minutes=30)
    assert res == {"pay_id": "p1", "status": "Created", "result_code": None,
                   "approval_url": "https://tpay.example/approve/p1"}
    assert p.complete("p1", 24900)["status"] == "Succeeded"
    assert ("POST", "/v1/tpay/payments/p1/completion") in seen
    assert seen.count(("POST", "/v1/tpay/access-token")) == 1  # ტოკენი ქეშირდება


def test_sandbox_refuses_production_url():
    with pytest.raises(ValueError):
        TbcSandboxProvider("https://api.tbcbank.ge", "k", "id", "secret")


def test_mock_cannot_capture_more_than_hold():
    m = MockProvider()
    pay_id = m.create(merchant_payment_id="hd", total_minor=30000)["pay_id"]
    with pytest.raises(Exception):
        m.complete(pay_id, 30100)


# --- აგენტი: „დავადასტურე" ბანკის გვერდზე, callback კი არ მოვიდა ---

def test_agent_funding_done_polls_adapter_when_callback_lost():
    from types import SimpleNamespace as NS

    from agent.loop import Session, ShoppingAgent

    w = World(ScriptedProvider(hold=SILENT))
    intent = w.intent()
    hold = w.hold(intent).json()
    assert hold["status"] == "pending_customer" and w.status(intent["id"]) == "awaiting_funds"

    def llm(system, messages, tools):
        return NS(stop_reason="end_turn", content=[NS(type="text", text="კარგი")])

    agent, s = ShoppingAgent(w.guard, w.merchants, llm=llm), Session()
    s.intent, s.pending = w.guard.get_mandate(intent["id"]), {"kind": "funding", "hold": hold}
    asyncio.run(agent.funding_done(s, True))
    assert s.pending is None and s.intent_status == "active"


# --- დემოს პანელი: ბანკის უარი ---

def test_demo_decline_fails_next_capture_once():
    w = World()
    _, cart = w.ready_cart()  # hold უკვე გავიდა, უარი შემდეგ ოპერაციაზე (ჩამოჭრა) მოქმედებს
    r = w.pay.post("/admin/demo/decline", json={"result_code": "decline_not_sufficient_funds"})
    assert r.status_code == 200 and r.json()["next_decline"] == "decline_not_sufficient_funds"
    p = w.pay_cart(cart)
    assert p["status"] == "declined" and p["decline"]["code"] == "decline_not_sufficient_funds"
    assert w.provider.forced is None  # მხოლოდ ერთხელ


def test_demo_decline_is_mock_only():
    w = World(provider=TbcSandboxProvider("http://tbc", "k", "c", "s"))
    r = w.pay.post("/admin/demo/decline", json={})
    assert r.status_code == 404


# --- TBC: sandbox-ის ჩართვა და გასაღების შემოწმება ---

def test_sandbox_mode_falls_back_to_mock_without_credentials(monkeypatch):
    from payment_adapter.api import default_provider
    monkeypatch.setenv("TBC_MODE", "sandbox")
    for n in ("TBC_API_KEY", "TBC_CLIENT_ID", "TBC_CLIENT_SECRET"):
        monkeypatch.setenv(n, "")
    assert default_provider().mode == "mock"
    monkeypatch.setenv("TBC_API_KEY", "k")
    monkeypatch.setenv("TBC_CLIENT_ID", "c")
    monkeypatch.setenv("TBC_CLIENT_SECRET", "s")
    monkeypatch.setenv("TBC_BASE_URL", "https://api.tbcbank.ge")  # ნამდვილი API აკრძალულია
    assert default_provider().mode == "mock"
    monkeypatch.setenv("TBC_BASE_URL", "https://test-api.tbcbank.ge/")
    assert default_provider().mode == "sandbox"


def _tbc(status: int, body: dict | None = None, seen: list | None = None) -> httpx.Client:
    def handler(req: httpx.Request) -> httpx.Response:
        if seen is not None:
            seen.append((req.method, req.url.path, req.headers.get("apikey"), req.content.decode()))
        return httpx.Response(status, json=body or {})
    return httpx.Client(transport=httpx.MockTransport(handler), base_url="https://test-api.tbcbank.ge")


def test_tbc_check_only_requests_token():
    from payment_adapter.tbc_check import check
    seen: list = []
    ok, msg = check("https://test-api.tbcbank.ge", "key", "cid", "sec",
                    http=_tbc(200, {"access_token": "t", "expires_in": 86400}, seen))
    assert ok and "TBC_MODE=sandbox" in msg
    assert [s[:3] for s in seen] == [("POST", "/v1/tpay/access-token", "key")]  # გადახდა არ იქმნება
    assert "client_id=cid" in seen[0][3]


def test_tbc_check_explains_failures():
    from payment_adapter.tbc_check import check
    assert not check("https://api.tbcbank.ge", "k", "c", "s")[0]  # ნამდვილი API-ს არც კი ვეხებით
    assert "TBC_API_KEY" in check("https://test-api.tbcbank.ge", "", "", "")[1]
    ok, msg = check("https://test-api.tbcbank.ge", "bad", "", "", http=_tbc(401))
    assert not ok and "401" in msg
    ok, msg = check("https://test-api.tbcbank.ge", "good", "", "", http=_tbc(400))
    assert not ok and "API Key მუშაობს" in msg
    ok, msg = check("https://test-api.tbcbank.ge", "good", "c", "s", http=_tbc(400))
    assert not ok and "client_id/client_secret არასწორია" in msg


def test_release_hold_frees_bank_preauth():
    """მისამართის შეცვლა: მიზანი უქმდება, ბანკში დაბლოკილი თანხა თავისუფლდება, ჩამოჭრა აღარ შეიძლება."""
    w = World()
    intent = w.intent()
    h = w.hold(intent).json()
    r = w.pay.post(f"/holds/{intent['id']}/release")
    assert r.status_code == 200 and r.json()["status"] == "released" and r.json()["hold_id"] == h["hold_id"]
    [bank] = w.provider.payments.values()
    assert bank["authorized"] == 0 and bank["status"] == "Returned"
    assert err(w.pay.post("/holds/im_unknown/release")) == "HOLD_NOT_FOUND"


# --- Flitt სატესტო მერჩანტი (MockTransport) ---

def _flitt_status(order_status, capture_status=None, capture_amount=None, reversal=0, code=""):
    info = json.dumps({"capture_status": capture_status, "capture_amount": capture_amount})
    return {"response": {"response_status": "success", "order_status": order_status, "response_code": code,
                         "reversal_amount": str(reversal), "additional_info": info}}


def test_flitt_signature_matches_docs_example():
    from payment_adapter.providers import flitt_signature
    params = {"server_callback_url": "http://myshop/callback/", "order_id": "TestOrder2", "currency": "GEL",
              "merchant_id": 1549901, "order_desc": "Test payment", "amount": 1000}
    # docs.flitt.com/api/building-signature-ის სტრიქონი (იქვე მოყვანილი hash ამ სტრიქონს არ ემთხვევა;
    # ცოცხალი API ჩვენს ხელმოწერას იღებს)
    expected = hashlib.sha1(b"test|1000|GEL|1549901|Test payment|TestOrder2|http://myshop/callback/").hexdigest()
    assert flitt_signature("test", params) == expected


def test_flitt_refuses_non_test_merchant():
    from payment_adapter.providers import FlittSandboxProvider
    with pytest.raises(ValueError):
        FlittSandboxProvider(merchant_id=1234567)


def test_flitt_provider_flow():
    from payment_adapter.providers import FlittSandboxProvider, flitt_signature
    state = {"order": "created", "capture": None, "captured": None, "reversal": 0}
    seen = []

    def handler(req: httpx.Request) -> httpx.Response:
        body = json.loads(req.content)["request"]
        assert body["merchant_id"] == 1549901 and body["signature"] == flitt_signature("test", body)
        seen.append(req.url.path)
        if req.url.path == "/api/checkout/url":
            assert body["preauth"] == "Y" and body["amount"] == 30000
            assert body["server_callback_url"] == "http://x/flitt/callback"
            return httpx.Response(200, json={"response": {"response_status": "success",
                                                          "checkout_url": "https://pay.flitt.com/c?token=t"}})
        if req.url.path == "/api/capture/order_id":
            state.update(capture="captured", captured=body["amount"] / 100)
            return httpx.Response(200, json={"response": {"response_status": "success", "capture_status": "captured"}})
        if req.url.path == "/api/reverse/order_id":
            state["reversal"] += body["amount"]
            return httpx.Response(200, json={"response": {"response_status": "success", "reverse_status": "approved"}})
        return httpx.Response(200, json=_flitt_status(state["order"], state["capture"], state["captured"],
                                                      state["reversal"]))

    http = httpx.Client(transport=httpx.MockTransport(handler), base_url="https://pay.flitt.com")
    p = FlittSandboxProvider(http=http)
    res = p.create(merchant_payment_id="hd_1", total_minor=30000, subtotal_minor=30000, shipping_minor=0,
                   currency="GEL", return_url="http://x/pay/return", callback_url="http://x/flitt/callback",
                   expiration_minutes=30)
    assert res["pay_id"].startswith("ag-hd_1-") and res["approval_url"] == "https://pay.flitt.com/c?token=t"
    assert p.get_status(res["pay_id"])["status"] == "Created"
    state.update(order="approved", capture="hold", captured=0.0)  # მომხმარებელმა ბარათით დაადასტურა
    assert p.get_status(res["pay_id"])["status"] == "WaitingConfirm"
    assert p.complete(res["pay_id"], 24900)["status"] == "Succeeded"
    assert p.cancel(res["pay_id"], 10000)["status"] == "PartialReturned"
    assert p.cancel(res["pay_id"], 14900)["status"] == "Returned"


def test_flitt_status_mapping():
    from payment_adapter.providers import FlittSandboxProvider
    m = FlittSandboxProvider._map
    assert m(_flitt_status("processing", code=1097)["response"]) == {"status": "Failed", "result_code": "flitt_1097"}
    assert m(_flitt_status("declined")["response"])["status"] == "Failed"
    assert m(_flitt_status("reversed", "hold", 0.0, 30000)["response"])["status"] == "Returned"  # hold გათავისუფლდა
    assert m(_flitt_status("expired")["response"])["status"] == "Expired"
    assert m(_flitt_status("processing")["response"])["status"] == "Processing"

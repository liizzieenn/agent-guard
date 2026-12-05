from tests.conftest import INTENT_REQ, SVC, UI


def active_intent(client) -> str:
    r = client.post("/mandates/intents", json=INTENT_REQ)
    assert r.status_code == 201
    intent_id = r.json()["id"]
    assert client.post(f"/mandates/intents/{intent_id}/approve", json={"method": "ui_click"},
                       headers=UI).json()["state"]["status"] == "awaiting_funds"
    r = client.post(f"/mandates/intents/{intent_id}/funding", json={"status": "held", "hold_id": "hd_1"}, headers=SVC)
    assert r.json()["state"]["status"] == "active"
    return intent_id


def test_health(client):
    body = client.get("/health").json()
    assert body["ok"] is True and body["version"] == "0.2" and body["preauth_mode"] == "intent"


def test_full_flow_over_http(client, decisions):
    intent_id = active_intent(client)
    res = client.post("/mandates/carts", json={"intent_id": intent_id, "merchant_id": "store_b",
                                               "quote_id": "q_b_7781"}).json()
    assert res["status"] == "signed"
    cart = res["cart"]

    did = decisions.issue(cart)
    r = client.post("/mandates/payments", json={"cart_id": cart["id"], "decision_id": did}, headers=SVC)
    assert r.status_code == 201
    pm = r.json()
    v = client.post("/mandates/verify", json={"mandate": pm}).json()
    assert v["valid"] and v["chain_ok"] and v["status"] == "issued" and v["reasons"] == []

    client.post(f"/mandates/payments/{pm['id']}/outcome", json={"status": "captured"}, headers=SVC)
    assert client.get(f"/mandates/{intent_id}").json()["state"]["status"] == "consumed"
    assert client.get(f"/mandates/{cart['id']}").json()["state"]["status"] == "paid"


def test_human_and_service_endpoints_need_tokens(client):
    intent_id = client.post("/mandates/intents", json=INTENT_REQ).json()["id"]
    # აგენტს (ტოკენის გარეშე) დასტური, დაფინანსება და გადახდა არ შეუძლია
    assert client.post(f"/mandates/intents/{intent_id}/approve").status_code == 403
    assert client.post(f"/mandates/intents/{intent_id}/approve", headers=SVC).status_code == 403
    assert client.post(f"/mandates/intents/{intent_id}/funding", json={"status": "held", "hold_id": "h"},
                       headers=UI).status_code == 403
    assert client.post("/mandates/payments", json={"cart_id": "cm_x", "decision_id": "fd_x"}).status_code == 403
    assert client.post(f"/mandates/{intent_id}/revoke").status_code == 403
    assert client.post(f"/mandates/{intent_id}/revoke", headers=UI).json()["state"]["status"] == "revoked"


def test_error_shape_matches_contract(client):
    r = client.post("/mandates/intents/im_nope/approve", headers=UI)
    assert r.status_code == 404
    err = r.json()["error"]
    assert err["code"] == "NOT_FOUND"
    assert set(err) == {"code", "message_ka", "message_en", "retryable", "trace_id", "details"}


def test_rejected_cart_has_reasons(client):
    intent_id = client.post("/mandates/intents", json=INTENT_REQ).json()["id"]
    res = client.post("/mandates/carts", json={"intent_id": intent_id, "merchant_id": "store_b",
                                               "quote_id": "q_b_7781"}).json()
    assert res["status"] == "rejected" and res["reasons"][0]["code"] == "INTENT_NOT_ACTIVE"


def test_idempotency_key_returns_same_intent(client):
    h = {"Idempotency-Key": "abc"}
    a = client.post("/mandates/intents", json=INTENT_REQ, headers=h).json()
    b = client.post("/mandates/intents", json=INTENT_REQ, headers=h).json()
    assert a["id"] == b["id"]


def test_intent_needs_full_ship_to(client):
    no_address = {k: v for k, v in INTENT_REQ.items() if k != "ship_to"}
    assert client.post("/mandates/intents", json=no_address).status_code == 422
    bad_phone = {**INTENT_REQ, "ship_to": {**INTENT_REQ["ship_to"], "phone": "12"}}
    assert client.post("/mandates/intents", json=bad_phone).status_code == 422


def test_404_and_bad_verify(client):
    assert client.get("/mandates/im_nope").status_code == 404
    assert client.post("/mandates/verify", json={}).status_code == 422

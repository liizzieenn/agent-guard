from tests.conftest import INTENT_REQ, cart_req, priced


def test_health(client):
    assert client.get("/health").json()["ok"] is True


def test_full_flow_over_http(client):
    r = client.post("/mandates/intents", json=INTENT_REQ)
    assert r.status_code == 201
    intent_id = r.json()["id"]
    intent = client.post(f"/mandates/intents/{intent_id}/approve", json={"method": "ui_click"}).json()
    assert intent["signature"]

    res = client.post("/mandates/carts", json=cart_req(intent_id)).json()
    assert res["status"] == "signed"
    cart = res["cart"]

    pm = client.post("/mandates/payments", json={"cart_id": cart["id"], "firewall_decision_id": "fd_1"})
    assert pm.status_code == 201
    v = client.post("/mandates/verify", json={"intent": intent, "cart": cart, "payment": pm.json()}).json()
    assert v == {"valid": True, "errors": []}

    got = client.get(f"/mandates/{intent_id}").json()
    assert got["state"] == "consumed"


def test_error_shape_matches_contract(client):
    intent_id = client.post("/mandates/intents", json=INTENT_REQ).json()["id"]
    r = client.post("/mandates/carts", json=cart_req(intent_id))
    assert r.status_code == 409
    err = r.json()["error"]
    assert err["code"] == "INTENT_NOT_APPROVED"
    assert set(err) == {"code", "message_ka", "message_en", "retryable", "trace_id", "details"}
    assert err["trace_id"].startswith("tr_")


def test_needs_human_over_http(client):
    intent_id = client.post("/mandates/intents", json=INTENT_REQ).json()["id"]
    client.post(f"/mandates/intents/{intent_id}/approve")
    res = client.post("/mandates/carts", json=cart_req(intent_id, **priced(25500))).json()
    assert res["status"] == "needs_human"
    done = client.post(f"/mandates/carts/{res['cart_id']}/human", json={"choice": "approve"}).json()
    assert done["status"] == "signed"


def test_404_and_bad_verify(client):
    assert client.get("/mandates/im_nope").status_code == 404
    assert client.post("/mandates/verify", json={}).status_code == 422

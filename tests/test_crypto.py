from common.crypto import canonical_json, hmac_sign, hmac_verify, sha256_hash
from common.ids import new_id


def test_canonical_json_is_order_independent_and_utf8():
    a = canonical_json({"b": 1, "a": "ქურთუკი"})
    assert a == canonical_json({"a": "ქურთუკი", "b": 1})
    assert a == '{"a":"ქურთუკი","b":1}'.encode()


def test_sign_and_verify_roundtrip():
    doc = {"id": "im_1", "x": [1, 2]}
    doc["signature"] = hmac_sign(doc, b"k", "kid1")
    assert hmac_verify(doc, {"kid1": b"k"})


def test_signature_ignores_signature_field_but_covers_everything_else():
    doc = {"id": "im_1", "amount": 100}
    doc["signature"] = hmac_sign(doc, b"k", "kid1")
    tampered = {**doc, "amount": 101}
    assert not hmac_verify(tampered, {"kid1": b"k"})


def test_verify_rejects_wrong_key_kid_alg_and_missing():
    doc: dict = {"id": "x"}
    doc["signature"] = hmac_sign(doc, b"k", "kid1")
    assert not hmac_verify(doc, {"kid1": b"other"})
    assert not hmac_verify(doc, {"kid2": b"k"})
    assert not hmac_verify({**doc, "signature": {**doc["signature"], "alg": "none"}}, {"kid1": b"k"})
    assert not hmac_verify({"id": "x"}, {"kid1": b"k"})


def test_sha256_hash_format():
    h = sha256_hash({"a": 1})
    assert h.startswith("sha256:") and len(h) == 7 + 64


def test_ids_have_prefix_and_ulid_length():
    i = new_id("im")
    assert i.startswith("im_") and len(i) == 3 + 26
    assert new_id("im") != i


def test_hash_and_signature_ignore_state():
    doc = {"id": "cm_1", "total": 100, "state": {"status": "signed"}}
    doc["signature"] = hmac_sign(doc, b"k", "kid1")
    moved = {**doc, "state": {"status": "paid"}}
    assert hmac_verify(moved, {"kid1": b"k"})
    assert sha256_hash(doc) == sha256_hash(moved) == sha256_hash({"id": "cm_1", "total": 100})

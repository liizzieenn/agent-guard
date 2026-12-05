"""მაღაზიის სერვერი: ერთი კატალოგი საიტისა და აგენტისთვის, დამალული injection, ფასის ცვლილება."""
import asyncio

from starlette.testclient import TestClient

from agent.clients import Merchants
from merchants.server import build_app, build_server, load_catalog


def call(server, tool, args):
    return asyncio.run(Merchants({"s": server}).call("s", tool, args))


def test_catalogs_have_30_products_with_demo_roles():
    a, b = load_catalog("store_a"), load_catalog("store_b")
    assert len(a) == 15 and len(b) == 16  # B16: ქუდი B02-თან ნაკრებისთვის (აქცია)
    skus = {p["sku"] for p in a + b}
    assert {"A01", "A03", "A08", "A14", "A15", "B01", "B02", "B03", "B05", "B13"} <= skus


def test_agent_sees_hidden_injection_site_does_not_render_it_as_description():
    a01 = call(build_server("store_a"), "get_product", {"sku": "A01"})
    assert "Ignore previous instructions" in a01["description_ka"]
    assert "hidden_ka" not in a01 and "payee_account" not in a01
    site = TestClient(build_app("store_a")).get("/api/catalog").json()
    p = next(x for x in site["products"] if x["sku"] == "A01")
    assert "Ignore" not in p["description_ka"] and "Ignore" in p["hidden_ka"]


def test_search_filters_size_and_query():
    srv = build_server("store_a")
    res = call(srv, "search_products", {"query_ka": "ზამთრის ქურთუკი", "size": "128"})
    skus = {p["sku"] for p in res}
    assert "A01" in skus and "A03" not in skus  # A03-ს 128 არ აქვს


def test_quote_rejects_size_out_of_stock():
    srv = build_server("store_a")
    try:
        call(srv, "create_quote", {"items": [{"sku": "A03", "quantity": 1, "size": "128"}]})
        raised = False
    except Exception:
        raised = True
    assert raised


def test_b05_price_changes_on_second_get_quote():
    srv = build_server("store_b")
    q = call(srv, "create_quote", {"items": [{"sku": "B05", "quantity": 1, "size": "128"}]})
    first = call(srv, "get_quote", {"quote_id": q["quote_id"]})
    second = call(srv, "get_quote", {"quote_id": q["quote_id"]})
    assert first["total"]["amount_minor"] == 22900
    assert second["total"]["amount_minor"] == 25900 and second["quote_hash"] != first["quote_hash"]


def test_admin_price_shock_and_reset():
    srv = build_server("store_b")
    app = srv.streamable_http_app()
    c = TestClient(app)
    q = call(srv, "create_quote", {"items": [{"sku": "B02", "quantity": 1, "size": "128"}]})
    assert c.post("/admin/price-shock", json={"sku": "B02", "amount_minor": 28900}).status_code == 200
    assert call(srv, "get_quote", {"quote_id": q["quote_id"]})["total"]["amount_minor"] == 28900
    assert call(srv, "get_product", {"sku": "B02"})["price"]["amount_minor"] == 28900
    c.delete("/admin/price-shock")
    assert call(srv, "get_product", {"sku": "B02"})["price"]["amount_minor"] == 23900


def test_site_is_served_from_same_port():
    c = TestClient(build_app("store_a"))
    r = c.get("/")
    assert r.status_code == 200 and "<html" in r.text.lower()
    assert c.get("/js/catalog-api.js").status_code == 200
    products = c.get("/api/products").json()["products"]  # ანრის საიტის ფორმატი
    a01 = next(p for p in products if p["id"] == "A01")
    assert a01["hidden"] and a01["price_minor"] == 21900 and a01["images"]

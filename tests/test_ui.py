"""UI-ის სრული სცენარი Streamlit AppTest-ით, ყალბი LLM-ით (API key არ სჭირდება)."""
from streamlit.testing.v1 import AppTest

from tests.test_agent import INTENT, make_agent


def test_ui_full_demo_flow():
    script = [
        [("propose_intent", INTENT)],
        [("search_products", {"merchant_id": "store_a", "query_ka": "ქურთუკი", "size": "128"}),
         ("search_products", {"merchant_id": "store_b", "query_ka": "ქურთუკი", "size": "128"})],
        [("create_quote", {"merchant_id": "store_a", "sku": "A01", "size": "128", "quantity": 5})],
        [("create_quote", {"merchant_id": "store_b", "sku": "B-JKT-128-NAVY", "size": "128", "quantity": 1})],
        lambda r: [("request_cart_mandate", {"quote_id": r[0]["quote_id"]})],
        lambda r: [("request_payment", {"cart_id": r[0]["cart_id"]})],
        "ვიყიდე ქურთუკი მაღაზია B-დან.",
    ]
    agent, _ = make_agent(script, decide_verdict="ask_human")
    at = AppTest.from_file("../ui/app.py", default_timeout=30)
    at.session_state["agent"] = agent
    at.run()
    assert not at.exception

    at.chat_input[0].set_value("შვილს ზამთრის ქურთუკი უნდა, 128 ზომა, 250₾-მდე").run()
    assert not at.exception
    assert any("მიზანი" in m.value for m in at.markdown)
    ok = [b for b in at.button if b.key == "ok_intent"]
    assert ok, "intent card missing"
    ok[0].click().run()
    assert not at.exception

    md = " ".join(m.value for m in at.markdown)
    assert "დაიბლოკა" in md                      # injection Firewall-ის ჟურნალში
    pay = [b for b in at.button if b.key == "ok_pay"]
    assert pay, "payment approval card missing"
    pay[0].click().run()
    assert not at.exception
    md = " ".join(m.value for m in at.markdown)
    assert "გადახდა შესრულდა" in md
    assert any("ვიყიდე" in m.value for m in at.markdown)

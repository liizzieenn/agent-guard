"""Explicit single-pen rehearsal used only for the isolated demo without LLM credentials."""
import json
import re
from types import SimpleNamespace
from uuid import uuid4


def pen_demo_planner(_prompt, messages, _tools):
    def call(name, **inputs):
        return SimpleNamespace(stop_reason="tool_use", content=[
            SimpleNamespace(type="tool_use", name=name, id=f"pen_{uuid4().hex[:12]}", input=inputs)
        ])

    def answer(text):
        return SimpleNamespace(stop_reason="end_turn", content=[SimpleNamespace(type="text", text=text)])

    last = messages[-1]["content"]
    if isinstance(last, str):
        if last.startswith("[UI] მომხმარებელმა მიზანი დაადასტურა"):
            return call("create_quote", merchant_id="store_main", sku="MS-6", quantity=1)
        if re.search(r"შეკვეთ|ვიყიდო|მიყიდე|ყიდვა|გავაგრძელოთ", last):
            return call("get_product", merchant_id="store_main", sku="MS-6")
        return answer("ეს კალმის Devnet სცენარია. აირჩიეთ „მაჩვენე კალამი“ და შემდეგ დაწერეთ „მინდა შეკვეთა“.")
    if not last:
        return answer("სცენარი ვერ გაგრძელდა.")
    result = json.loads(last[0]["content"])
    if "quote_id" in result:
        return call("request_cart_mandate", quote_id=result["quote_id"])
    if result.get("status") == "signed":
        return call("request_payment", cart_id=result["cart_id"])
    if result.get("sku") == "MS-6":
        return call("request_checkout_details", merchant_id="store_main", sku="MS-6", quantity=1)
    if result.get("status") == "captured":
        return answer(f"მაღაზიამ Solana Devnet-ის გადარიცხვა დაადასტურა. შეკვეთა {result.get('order_id')}.")
    if result.get("status") == "blocked":
        note = ("8 ₾-იანი ჯამი აჭარბებს თქვენს ლიმიტს." if "OVER_BUDGET" in result.get("reason_codes", [])
                else "გადახდა უსაფრთხოების შემოწმებამ შეაჩერა.")
        return answer(f"{note} Devnet ტრანზაქცია არ გაგზავნილა.")
    return answer("შეკვეთა ამჯერად ვერ დადასტურდა. გადახდას ავტომატურად აღარ გავიმეორებ.")

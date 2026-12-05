import asyncio

import httpx
import pytest

from agent.clients import Guard, Merchants, ToolError
from agent.loop import Session, ShoppingAgent
from ui import auth, personal_data


@pytest.fixture(autouse=True)
def tmp_db(tmp_path, monkeypatch):
    monkeypatch.setenv("AGENT_GUARD_DB", str(tmp_path / "test.db"))


def users() -> tuple[auth.User, auth.User]:
    return (
        auth.register("ნინო", "nino@example.ge", "საიდუმლო-123"),
        auth.register("ლიზი", "lizi@example.ge", "საიდუმლო-456"),
    )


def test_preferences_are_private_and_can_be_updated_or_forgotten():
    nino, lizi = users()
    personal_data.remember(nino.id, "coffee", "არაბიკა, 250 გ, მაქს. 20₾")
    personal_data.remember(nino.id, "coffee", "არაბიკა, 500 გ, მაქს. 35₾")

    assert [(p.topic, p.details_ka) for p in personal_data.preferences(nino.id)] == [
        ("coffee", "არაბიკა, 500 გ, მაქს. 35₾")
    ]
    assert personal_data.preferences(lizi.id) == []
    assert personal_data.forget(nino.id, "coffee")
    assert personal_data.preferences(nino.id) == []


def test_subscription_plans_are_private_and_never_activated():
    nino, lizi = users()
    record = personal_data.save_subscription_record(
        nino.id, "product", "ჩემი ყავის გეგმა", "არაბიკა, 250 გ", 20, "monthly", "ყოველთვიურად",
    )
    context = personal_data.AgentData().context(nino.id)

    assert record.price_minor == 2000
    assert context["saved_subscription_plans"][0]["id"] == record.id
    assert "აქტიური არ არის" in context["subscription_notice"]
    assert personal_data.subscription_records(lizi.id) == []
    assert not personal_data.remove_subscription_record(lizi.id, record.id)
    assert personal_data.remove_subscription_record(nino.id, record.id)


@pytest.mark.parametrize("value", ["ბარათი 4111 1111 1111 1111", "ტელეფონი 599 12 34 56"])
def test_personal_data_rejects_card_and_phone_details(value):
    nino, _ = users()
    with pytest.raises(ValueError):
        personal_data.remember(nino.id, "coffee", value)


def test_subscription_plan_validates_kind_and_interval():
    nino, _ = users()
    with pytest.raises(ValueError, match="ტიპი"):
        personal_data.save_subscription_record(nino.id, "unknown", "გეგმა", "", None, "monthly")
    with pytest.raises(ValueError, match="პერიოდი"):
        personal_data.save_subscription_record(nino.id, "membership", "გეგმა", "", None, "daily")


def test_agent_memory_tools_are_account_scoped_and_do_not_need_a_purchase():
    nino, lizi = users()
    client = httpx.Client()
    agent = ShoppingAgent(Guard(client, client, client), Merchants({}), user_data=personal_data.AgentData())
    nino_session = Session(user_id=nino.id)
    lizi_session = Session(user_id=lizi.id)

    asyncio.run(agent._exec(nino_session, "remember_preference",
                            {"topic": "coffee", "details_ka": "არაბიკა, 250 გ, მაქს. 20₾"}))
    context = asyncio.run(agent._exec(nino_session, "get_personal_context", {}))
    other_context = asyncio.run(agent._exec(lizi_session, "get_personal_context", {}))

    assert context["preferences"][0]["details_ka"] == "არაბიკა, 250 გ, მაქს. 20₾"
    assert other_context["preferences"] == []


def test_agent_only_saves_subscription_records_without_activating_them():
    nino, _ = users()
    client = httpx.Client()
    agent = ShoppingAgent(Guard(client, client, client), Merchants({}), user_data=personal_data.AgentData())

    result = asyncio.run(agent._exec(Session(user_id=nino.id), "save_subscription_plan", {
        "kind": "membership", "name_ka": "უფასო მიწოდების გეგმა", "interval": "monthly", "price_gel": 9.99,
    }))

    assert result["status"] == "saved_only"
    assert result["plan"]["price_minor"] == 999
    assert personal_data.subscription_records(nino.id)[0].id == result["plan"]["id"]


def test_guest_cannot_save_private_memory():
    client = httpx.Client()
    agent = ShoppingAgent(Guard(client, client, client), Merchants({}), user_data=personal_data.AgentData())

    with pytest.raises(ToolError, match="მხოლოდ შესული ანგარიშისთვის"):
        asyncio.run(agent._exec(Session(), "remember_preference",
                                {"topic": "coffee", "details_ka": "არაბიკა"}))

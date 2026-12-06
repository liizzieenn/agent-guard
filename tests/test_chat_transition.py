"""Inspect browser-bound deltas before completion, not just AppTest's final element tree."""
import asyncio

import pytest
from streamlit.runtime.forward_msg_queue import ForwardMsgQueue

from tests.test_ui import app_with
from ui.components.demo import EXAMPLE, GIFT_EXAMPLE, SCENARIOS


@pytest.mark.parametrize(("shortcut", "message", "method"), [
    (None, "შარვალი", "send"),
    ("demo_shop", SCENARIOS[0][3], "send"),
    ("example", EXAMPLE, "quick_thermos_search"),
    ("gift_example", GIFT_EXAMPLE, "quick_gift_search"),
])
def test_outgoing_transition_clears_welcome_before_the_reply(monkeypatch, tmp_path, shortcut, message, method):
    monkeypatch.setenv("AGENT_GUARD_DB", str(tmp_path / "transition.db"))
    deltas = []

    def capture(msg):
        if msg.HasField("delta") and msg.delta.WhichOneof("type") == "new_element":
            element = msg.delta.new_element
            deltas.append((tuple(msg.metadata.delta_path), element.WhichOneof("type"),
                           element.markdown.body if element.HasField("markdown") else ""))

    monkeypatch.setattr(ForwardMsgQueue, "_before_enqueue_msg", staticmethod(capture))
    at = app_with("unused")
    welcome_path = next(path[:-1] for path, kind, markdown in deltas if '<div class="ag-hello">' in markdown)
    deltas.clear()
    pending_deltas = []

    async def wait_for_reply(_session, text):
        assert text == message
        pending_deltas.extend(deltas)
        await asyncio.sleep(0.025)
        return "სატესტო პასუხი."

    monkeypatch.setattr(at.session_state["agent"], method, wait_for_reply)
    if shortcut is None:
        at.chat_input[0].set_value(message).run()
    else:
        at.button(key=shortcut).click().run()

    assert not at.exception
    clear = pending_deltas.index((welcome_path, "empty", ""))
    outgoing = next(i for i, (_, kind, markdown) in enumerate(pending_deltas)
                    if kind == "markdown" and markdown == message)
    assert clear < outgoing
    assert not any('<div class="ag-hello">' in markdown or '<div class="ag-sc-t">' in markdown
                   for _, _, markdown in pending_deltas)
    assert [bubble.markdown[0].value for bubble in at.chat_message] == [message, "სატესტო პასუხი."]

"""Chat history shows a reply as text whatever shape the provider stored it in."""

from langchain_core.messages import AIMessage, HumanMessage

from core.services.chat_history_formatter import format_chat_history


def text_parts(history) -> list[str]:
    turns = history["messages"] if isinstance(history, dict) else history
    return [
        part["text"]
        for turn in turns
        for part in turn.get("parts", [])
        if part.get("type") == "text"
    ]


def test_a_reply_stored_as_content_blocks_is_shown_as_text():
    messages = [
        HumanMessage(content="How many survived?", id="h1"),
        AIMessage(
            content=[
                {"type": "text", "text": "342 passengers ", "extras": {"signature": "abc"}},
                {"type": "text", "text": "survived."},
            ],
            id="a1",
        ),
    ]

    texts = text_parts(format_chat_history(messages, thread_id="t1"))

    assert texts == ["How many survived?", "342 passengers survived."]


def test_a_reply_stored_as_a_string_is_unchanged():
    messages = [HumanMessage(content="Hi", id="h1"), AIMessage(content="Hello.", id="a1")]

    assert text_parts(format_chat_history(messages, thread_id="t1")) == ["Hi", "Hello."]

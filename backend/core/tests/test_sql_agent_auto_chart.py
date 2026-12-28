"""A chart the user asked for is drawn even when the model does not ask twice.

Some models run the query for a chart and then answer in words, never calling
the chart tool. The graph is run here for real, with a small SQLite file as
the database and a scripted stand-in for the model.
"""

from __future__ import annotations

import json
import sqlite3
from types import SimpleNamespace

import pytest
from langchain_community.utilities.sql_database import SQLDatabase
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from sqlalchemy import create_engine

from core import sql_agent as agent
from core.services.sql_prompt import build_system_prompt
from core.services.sql_toolkit import chart_of
from core.sql_agent import UserContext

STOCK = "SELECT name, qty FROM items ORDER BY name"

pytestmark = pytest.mark.django_db


@pytest.fixture
def context(tmp_path):
    path = tmp_path / "shop.sqlite"
    with sqlite3.connect(path) as db:
        db.execute("CREATE TABLE items (name TEXT, qty INTEGER, colour TEXT)")
        db.executemany(
            "INSERT INTO items VALUES (?, ?, ?)", [("apple", 3, "red"), ("pear", 5, "green")]
        )
    database = SQLDatabase(create_engine(f"sqlite:///{path}"))
    connection = SimpleNamespace(dialect="sqlite", type="sqlite")
    return UserContext(user_id="1", db=database, connection=connection, model="groq:any")


def call(name, call_id="1", **args):
    return AIMessage(content="", tool_calls=[{"name": name, "args": args, "id": call_id}])


def run(context, monkeypatch, question, *replies):
    """Run one question; the model gives `replies` in order."""
    seen: list = []
    script = iter(replies)

    def invoke(messages):
        seen.append(messages)
        return next(script)

    model = SimpleNamespace(invoke=invoke)
    monkeypatch.setattr(agent, "_llm_with_tools", lambda _ref: model)
    state = agent.sql_graph.compile().invoke(
        {"messages": [HumanMessage(content=question)]},
        context=context,
        config={"recursion_limit": agent.GRAPH_STEP_LIMIT},
    )
    return state["messages"], seen


def charts_in(messages) -> list[dict]:
    """Every chart of the turn, whether it came with a query or from the chart tool."""
    charts = []
    for message in messages:
        if not isinstance(message, ToolMessage):
            continue
        with_query = chart_of(message)
        if with_query:
            charts.append(json.loads(with_query["chartjs_json"]))
        elif message.content.startswith("CHART_JSON:"):
            charts.append(json.loads(message.content.removeprefix("CHART_JSON:")))
    return charts


# ── The model marked its query as being for a chart ─────────────────


def test_a_query_marked_for_a_chart_is_charted_without_a_second_call(context, monkeypatch):
    messages, seen = run(
        context,
        monkeypatch,
        "How much stock is there?",
        call("run_sql_query", query=STOCK, for_chart=True, chart_type="bar", chart_title="Stock"),
        AIMessage(content="Pears lead with 5."),  # answers in words; never asks for the chart
    )

    (chart,) = charts_in(messages)
    assert chart["type"] == "bar"
    assert chart["data"]["labels"] == ["apple", "pear"]
    assert chart["data"]["datasets"][0]["data"] == [3, 5]
    assert "Stock" in json.dumps(chart)
    assert messages[-1].content == "Pears lead with 5."
    # The model is told the chart is shown, but never reads the chart itself.
    query_reply = next(m for m in messages if getattr(m, "name", "") == "run_sql_query")
    assert "bar chart of this result is now shown to the user" in query_reply.content
    assert "labels" not in query_reply.content and "CHART_JSON" not in query_reply.content
    assert len(seen) == 2


def test_no_tool_call_is_invented_for_the_chart(context, monkeypatch):
    """A provider can refuse a conversation holding a call its model never made.

    So the chart travels beside the query's result, and the conversation holds
    only the calls the model really made.
    """
    messages, _ = run(
        context,
        monkeypatch,
        "Stock?",
        call("run_sql_query", query=STOCK, for_chart=True, chart_type="line"),
        AIMessage(content="Done."),
    )

    calls = [c["name"] for m in messages if isinstance(m, AIMessage) for c in m.tool_calls]
    assert calls == ["run_sql_query"]
    drawn = chart_of(next(m for m in messages if getattr(m, "name", "") == "run_sql_query"))
    assert (drawn["chart_type"], drawn["title"]) == ("line", "qty by name")


def test_history_shows_a_chart_that_came_with_a_query(context, monkeypatch):
    from core.services.chat_history_formatter import format_chat_history

    messages, _ = run(
        context,
        monkeypatch,
        "Stock?",
        call("run_sql_query", query=STOCK, for_chart=True, chart_type="bar", chart_title="Stock"),
        AIMessage(content="Done."),
    )

    history = format_chat_history(messages, thread_id="t1")
    turns = history["messages"] if isinstance(history, dict) else history
    parts = [p for turn in turns for p in turn["parts"] if p.get("tool_name") == "generate_chart"]
    assert [p["type"] for p in parts] == ["tool-call", "tool-result"]
    assert parts[0]["args"] == {"chart_type": "bar", "title": "Stock"}
    assert parts[0]["tool_call_id"] == parts[1]["tool_call_id"]
    assert parts[1]["content"].startswith("CHART_JSON:") and "apple" in parts[1]["content"]


def test_only_the_flag_or_only_the_type_is_enough(context, monkeypatch):
    for flags in ({"for_chart": True}, {"chart_type": "doughnut"}):
        fresh = UserContext(user_id="1", db=context.db, connection=context.connection)
        messages, _ = run(
            fresh,
            monkeypatch,
            "Stock?",
            call("run_sql_query", query=STOCK, **flags),
            AIMessage(content="Done."),
        )
        (chart,) = charts_in(messages)
        assert chart["type"] == flags.get("chart_type", "bar")


def test_a_chart_the_model_then_asks_for_itself_is_not_drawn_twice(context, monkeypatch):
    messages, _ = run(
        context,
        monkeypatch,
        "Stock?",
        call("run_sql_query", query=STOCK, for_chart=True, chart_type="bar"),
        call("generate_chart", "2", chart_type="bar", title="Stock"),
        AIMessage(content="Done."),
    )

    assert len(charts_in(messages)) == 1
    second = [m for m in messages if getattr(m, "name", "") == "generate_chart"][-1]
    assert second.content.startswith("This chart is already shown")


def test_the_model_can_still_ask_for_another_chart_type(context, monkeypatch):
    messages, _ = run(
        context,
        monkeypatch,
        "Stock?",
        call("run_sql_query", query=STOCK, for_chart=True, chart_type="bar"),
        call("generate_chart", "2", chart_type="doughnut", title="Stock share"),
        AIMessage(content="Done."),
    )

    assert [c["type"] for c in charts_in(messages)] == ["bar", "doughnut"]


def test_a_marked_query_of_the_wrong_shape_draws_nothing_and_says_why(context, monkeypatch):
    messages, _ = run(
        context,
        monkeypatch,
        "Stock?",
        call("run_sql_query", query="SELECT name, qty, colour FROM items", for_chart=True),
        AIMessage(content="Done."),
    )

    assert charts_in(messages) == []
    reply = next(m for m in messages if getattr(m, "name", "") == "run_sql_query")
    assert "No chart was drawn" in reply.content and "this result has 3" in reply.content


# ── The model did not mark it, but the user asked for a chart ───────


@pytest.mark.parametrize(
    ("question", "kind"),
    [
        ("Show a bar chart of the stock.", "bar"),
        ("Plot the stock per item", "bar"),
        ("Can you visualise the stock?", "bar"),
        ("Give me a pie of the stock", "doughnut"),
        ("Graph the stock as a line", "line"),
    ],
)
def test_a_chart_asked_for_in_words_is_drawn_when_the_model_forgets(
    context, monkeypatch, question, kind
):
    messages, _ = run(
        context,
        monkeypatch,
        question,
        call("run_sql_query", query=STOCK),  # no flag, no chart type
        AIMessage(content="Pears lead with 5."),
    )

    (chart,) = charts_in(messages)
    assert chart["type"] == kind
    assert chart["data"]["datasets"][0]["data"] == [3, 5]


def test_without_a_flag_or_the_word_nothing_is_drawn(context, monkeypatch):
    messages, _ = run(
        context,
        monkeypatch,
        "How much stock is there?",
        call("run_sql_query", query=STOCK),
        AIMessage(content="Eight in total."),
    )

    assert charts_in(messages) == []


def test_words_alone_do_not_chart_a_result_without_numbers(context, monkeypatch):
    messages, _ = run(
        context,
        monkeypatch,
        "Chart the stock",
        call("run_sql_query", query="SELECT name, colour FROM items"),
        AIMessage(content="Done."),
    )

    assert charts_in(messages) == []


def test_words_alone_draw_one_chart_per_question(context, monkeypatch):
    """A first, exploratory query must not leave a second chart behind."""
    messages, _ = run(
        context,
        monkeypatch,
        "Chart the stock",
        call("run_sql_query", query=STOCK),
        call("run_sql_query", "2", query="SELECT name, qty FROM items WHERE qty > 4"),
        AIMessage(content="Done."),
    )

    assert len(charts_in(messages)) == 1


def test_a_marked_query_wins_over_an_earlier_guess(context, monkeypatch):
    """The model's own chart request is always honoured, also after a guess."""
    messages, _ = run(
        context,
        monkeypatch,
        "Chart the stock",
        call("run_sql_query", query=STOCK),
        call(
            "run_sql_query",
            "2",
            query="SELECT name, qty FROM items WHERE qty > 4",
            for_chart=True,
            chart_type="doughnut",
        ),
        AIMessage(content="Done."),
    )

    assert [c["type"] for c in charts_in(messages)] == ["bar", "doughnut"]


# ── The prompt ──────────────────────────────────────────────────────


def test_the_prompt_tells_the_model_to_mark_the_query():
    prompt = build_system_prompt(dialect="sqlite")

    assert "for_chart=true" in prompt and "chart_title" in prompt
    assert "drawn for the user automatically" in prompt
    assert "exactly 2 columns" in prompt

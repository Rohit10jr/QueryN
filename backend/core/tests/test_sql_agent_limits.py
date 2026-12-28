"""One question cannot keep the SQL agent busy for ever.

A model can get stuck sending the same query again and again. The graph is
run here for real, with a small SQLite file as the database and a scripted
stand-in for the model, so no provider is called.
"""

from __future__ import annotations

import sqlite3
from types import SimpleNamespace

import pytest
from langchain_community.utilities.sql_database import SQLDatabase
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from sqlalchemy import create_engine

from core import sql_agent as agent
from core.sql_agent import (
    MAX_TOOL_ROUNDS,
    REPEATED_QUERY,
    UserContext,
    generate_chart,
    run_sql_query,
)

SQL = "SELECT name, qty FROM items ORDER BY name"


@pytest.fixture
def context(tmp_path):
    path = tmp_path / "shop.sqlite"
    with sqlite3.connect(path) as db:
        db.execute("CREATE TABLE items (name TEXT, qty INTEGER)")
        db.executemany("INSERT INTO items VALUES (?, ?)", [("apple", 3), ("pear", 5)])
    database = SQLDatabase(create_engine(f"sqlite:///{path}"))
    connection = SimpleNamespace(dialect="sqlite", type="sqlite")
    return UserContext(user_id="1", db=database, connection=connection, model="groq:any")


@pytest.fixture
def runs(mocker):
    """Counts the queries that really reach the database."""
    return mocker.spy(agent, "execute_sql_query")


def query(context, sql, **flags):
    """What the model reads back from the query tool."""
    return run_sql_query.func(query=sql, runtime=SimpleNamespace(context=context), **flags)[0]


# ── The same query twice ────────────────────────────────────────────


def test_a_query_sent_again_is_answered_without_running_it(context, runs):
    first = query(context, SQL)

    second = query(context, SQL)

    assert runs.call_count == 1
    assert second.startswith(REPEATED_QUERY)
    assert first in second  # the model still gets the result
    assert "Do not send it again" in second


@pytest.mark.parametrize(
    "again",
    [
        SQL + ";",
        SQL.lower(),
        "  " + SQL.replace(" ", "  ") + " ;\n",
        SQL.replace(" FROM", "\nFROM"),
    ],
)
def test_spacing_case_and_a_final_semicolon_do_not_make_a_new_query(context, runs, again):
    query(context, SQL)

    assert query(context, again).startswith(REPEATED_QUERY)
    assert runs.call_count == 1


def test_a_different_query_is_run(context, runs):
    query(context, SQL)

    reply = query(context, "SELECT name FROM items WHERE qty > 4")

    assert runs.call_count == 2
    assert "pear" in reply and not reply.startswith(REPEATED_QUERY)


def test_a_query_that_failed_is_not_tried_again(context, runs):
    first = query(context, "SELECT nothing FROM nowhere")

    second = query(context, "SELECT nothing FROM nowhere")

    assert first.startswith("ERROR")
    assert second.startswith(REPEATED_QUERY) and "ERROR" in second
    assert runs.call_count == 1


def test_a_chart_can_still_be_drawn_after_a_repeated_query(context):
    """A model may send the query again only to ask for a chart of it."""
    query(context, SQL)
    query(context, "SELECT name FROM items")  # another query in between
    repeat = query(context, SQL)

    chart = generate_chart.func(
        chart_type="bar", title="Stock", runtime=SimpleNamespace(context=context)
    )

    assert repeat.startswith(REPEATED_QUERY)
    assert chart.startswith("CHART_JSON:") and "apple" in chart


def test_a_repeated_query_marked_for_a_chart_brings_the_chart(context):
    query(context, SQL)

    reply, drawn = run_sql_query.func(
        query=SQL, runtime=SimpleNamespace(context=context), for_chart=True, chart_type="line"
    )

    assert reply.startswith(REPEATED_QUERY) and "line chart of this result is now shown" in reply
    assert drawn["chart"]["chart_type"] == "line" and "apple" in drawn["chart"]["chartjs_json"]


def test_the_next_question_starts_with_nothing_remembered(context, runs):
    query(context, SQL)

    fresh = UserContext(user_id="1", db=context.db, connection=context.connection)

    assert not query(fresh, SQL).startswith(REPEATED_QUERY)
    assert runs.call_count == 2


# ── A model that never stops asking ─────────────────────────────────


class StuckModel:
    """Asks for the same query every time it is offered tools."""

    def __init__(self, with_tools: bool, calls: list):
        self.with_tools = with_tools
        self.calls = calls

    def invoke(self, messages):
        self.calls.append({"tools": self.with_tools, "system": messages[0].content})
        if not self.with_tools:
            return AIMessage(content="I found two items: apple and pear.")
        n = len(self.calls)
        return AIMessage(
            content="",
            tool_calls=[{"name": "run_sql_query", "args": {"query": SQL}, "id": f"call-{n}"}],
        )


@pytest.fixture
def stuck(monkeypatch):
    calls: list = []
    monkeypatch.setattr(agent, "_llm_with_tools", lambda _ref: StuckModel(True, calls))
    monkeypatch.setattr(agent, "_llm_without_tools", lambda _ref: StuckModel(False, calls))
    return calls


@pytest.mark.django_db
def test_a_model_stuck_on_one_query_is_stopped_and_still_answers(context, stuck, runs):
    graph = agent.sql_graph.compile()

    state = graph.invoke(
        {"messages": [HumanMessage(content="What is in stock?")]},
        context=context,
        config={"recursion_limit": agent.GRAPH_STEP_LIMIT},
    )

    assert runs.call_count == 1  # the database saw the query once, not dozens of times
    assert [c["tools"] for c in stuck] == [True] * MAX_TOOL_ROUNDS + [False]
    assert "Step limit reached" in stuck[-1]["system"]
    assert "Step limit reached" not in stuck[0]["system"]
    assert state["messages"][-1].content == "I found two items: apple and pear."
    assert not state["messages"][-1].tool_calls


def tool_round(n: int) -> list:
    call = {"name": "list_tables", "args": {}, "id": f"c{n}"}
    return [
        AIMessage(content="", tool_calls=[call]),
        ToolMessage(content="items", name="list_tables", tool_call_id=f"c{n}"),
    ]


def test_rounds_are_counted_for_the_current_question_only():
    earlier = [
        HumanMessage(content="first"),
        *tool_round(1),
        *tool_round(2),
        AIMessage(content="ok"),
    ]
    current = [HumanMessage(content="second"), *tool_round(3)]

    assert agent._tool_rounds_this_turn(earlier + current) == 1
    assert agent._tool_rounds_this_turn(earlier) == 2


def test_a_tool_call_written_after_the_limit_is_dropped(context, monkeypatch):
    """With no tools offered a model can still write a call; the turn must end."""
    still_asking = AIMessage(
        content="Let me check once more.",
        tool_calls=[{"name": "run_sql_query", "args": {"query": SQL}, "id": "late"}],
    )
    monkeypatch.setattr(
        agent, "_llm_without_tools", lambda _ref: SimpleNamespace(invoke=lambda _m: still_asking)
    )
    messages = [HumanMessage(content="q")]
    for n in range(MAX_TOOL_ROUNDS):
        messages += tool_round(n)

    result = agent.call_model({"messages": messages}, SimpleNamespace(context=context))

    reply = result["messages"][0]
    assert reply.content == "Let me check once more." and not reply.tool_calls
    assert agent.should_continue({"messages": [*messages, reply]}) == agent.END


def test_the_graph_library_is_given_a_real_limit_too():
    """Its own default is 10000 steps, which stopped nothing."""
    assert agent.GRAPH_STEP_LIMIT < 100
    assert agent.GRAPH_STEP_LIMIT > MAX_TOOL_ROUNDS * 2

"""The SQL agent endpoint: what it streams, what it saves, and run control.

The compiled graph is replaced by a fake that replays scripted events, so no
model is called and no query runs. The connection points at a small SQLite
file because the view opens it before starting the run.
"""

from __future__ import annotations

import json
import sqlite3
from types import SimpleNamespace

import pytest
from django.contrib.auth import get_user_model
from langchain_core.messages import AIMessage, AIMessageChunk, ToolMessage

from conftest import TEST_DEFAULT_MODEL, TEST_MODELS, TEST_OTHER_MODEL
from core import sql_agent as view_module
from core.models import ChatSession, Connection, Result, TokenUsage
from core.services import run_registry

URL = "/api/sql-agent/"
SQL = "SELECT name, qty FROM items"
ANSWER = "There are two items."


def scripted_run():
    """One full turn: the model asks for a query and a chart, then answers."""
    ask = AIMessage(
        content="",
        tool_calls=[
            {"name": "run_sql_query", "args": {"query": SQL, "for_chart": True}, "id": "1"}
        ],
        usage_metadata={"input_tokens": 10, "output_tokens": 5, "total_tokens": 15},
    )
    rows = ToolMessage(content="Columns: ['name', 'qty']", name="run_sql_query", tool_call_id="1")
    chart = ToolMessage(
        content='CHART_JSON:{"type": "bar"}', name="generate_chart", tool_call_id="2"
    )
    return [
        ("updates", {"agent": {"messages": [ask]}}),
        ("updates", {"tools": {"messages": [rows]}}),
        ("updates", {"tools": {"messages": [chart]}}),
        ("messages", (AIMessageChunk(content=ANSWER), {"langgraph_node": "agent"})),
        # Tokens from other nodes (the summariser) must not reach the client.
        ("messages", (AIMessageChunk(content="hidden"), {"langgraph_node": "summarize"})),
    ]


class FakeGraph:
    """Stands in for the compiled graph: replays scripted events."""

    def __init__(self, events=None, reply=ANSWER, on_event=None, fail=None):
        self.events = scripted_run() if events is None else events
        self.reply = reply
        self.on_event = on_event
        self.fail = fail
        self.context = None

    def stream(self, *_args, **kwargs):
        self.context = kwargs.get("context")
        if self.fail:
            raise self.fail
        for event in self.events:
            if self.on_event:
                self.on_event()
            yield event

    def get_state(self, _config):
        return SimpleNamespace(values={"messages": [AIMessage(content=self.reply)]})

    def update_state(self, *_args, **_kwargs):
        pass


@pytest.fixture(autouse=True)
def isolate(monkeypatch):
    """No model, memory or search calls; start each test with no runs in flight."""
    monkeypatch.setattr(view_module, "generate_chat_title", lambda _text: "Item count")
    monkeypatch.setattr(view_module.ltm, "extract_and_store", lambda *a, **k: None)
    monkeypatch.setattr("core.services.search_index.reindex_thread", lambda *a, **k: None)
    run_registry._RUNS.clear()
    run_registry._BY_THREAD.clear()
    yield
    run_registry._RUNS.clear()
    run_registry._BY_THREAD.clear()


@pytest.fixture
def connection(user, tmp_path):
    path = tmp_path / "shop.sqlite"
    with sqlite3.connect(path) as db:
        db.execute("CREATE TABLE items (name TEXT, qty INTEGER)")
    return Connection.objects.create(
        user=user,
        dsn=f"sqlite:///{path}",
        database="shop",
        name="Shop",
        type=Connection.ConnectionType.SQLITE,
        dialect="sqlite",
    )


def use(monkeypatch, graph):
    monkeypatch.setattr(view_module, "sql_agent", graph)
    return graph


def events_of(response) -> list[dict]:
    body = b"".join(response.streaming_content).decode()
    return [json.loads(line[6:]) for line in body.split("\n\n") if line.startswith("data: ")]


def ask(client, connection, **extra):
    body = {"query": "How many items?", "connection_id": str(connection.id), **extra}
    return client.post(URL, body, format="json")


@pytest.mark.django_db
def test_a_first_question_streams_the_whole_turn_in_order(authed_client, connection, monkeypatch):
    use(monkeypatch, FakeGraph())

    events = events_of(ask(authed_client, connection))

    assert [e["type"] for e in events] == [
        "thread_created",
        "run_started",
        "tool_start",
        "result",
        "tool_result",
        "result",
        "tool_result",
        "result",
        "token",
        "done",
        "title",
    ]
    assert events[0]["connection_id"] == str(connection.id)
    assert events[1]["run_id"]
    assert [e["result_type"] for e in events if e["type"] == "result"] == [
        "SQL_QUERY_STRING",
        "SQL_QUERY_RUN_RESULT",
        "CHART_GENERATION_RESULT",
    ]
    assert [e["text"] for e in events if e["type"] == "token"] == [ANSWER]
    assert events[-2]["text"] == ANSWER
    assert events[-1]["title"] == "Item count"


@pytest.mark.django_db
def test_a_turn_saves_the_chat_its_results_and_its_token_use(
    authed_client, connection, user, monkeypatch
):
    use(monkeypatch, FakeGraph())

    events = events_of(ask(authed_client, connection))

    thread_id = events[0]["thread_id"]
    chat = ChatSession.objects.get(thread_id=thread_id)
    assert (chat.user, chat.connection, chat.title) == (user, connection, "Item count")

    saved = {r.type: r for r in Result.objects.filter(thread_id=thread_id)}
    assert json.loads(saved["SQL_QUERY_STRING"].content) == {"sql": SQL, "for_chart": True}
    assert json.loads(saved["CHART_GENERATION_RESULT"].content) == {
        "chartjs_json": '{"type": "bar"}',
        "chart_type": "bar",
    }
    # Chart -> run result -> query, the chain the chart refresh route follows.
    assert saved["CHART_GENERATION_RESULT"].linked_id == saved["SQL_QUERY_RUN_RESULT"].id
    assert saved["SQL_QUERY_RUN_RESULT"].linked_id == saved["SQL_QUERY_STRING"].id
    # The ids sent to the client are the ids of the saved rows.
    assert {e["result_id"] for e in events if e["type"] == "result"} == {
        str(r.id) for r in saved.values()
    }

    usage = TokenUsage.objects.get(thread_id=thread_id)
    assert (usage.user, usage.input_tokens, usage.output_tokens, usage.total_tokens) == (
        user,
        10,
        5,
        15,
    )
    assert run_registry.find_by_thread(str(user.id), "sql", thread_id) is None


@pytest.mark.django_db
def test_a_query_repeated_in_one_turn_is_saved_and_shown_once(
    authed_client, connection, monkeypatch
):
    def asks(call_id):
        call = {"name": "run_sql_query", "args": {"query": SQL}, "id": call_id}
        return ("updates", {"agent": {"messages": [AIMessage(content="", tool_calls=[call])]}})

    def answers(call_id, content):
        message = ToolMessage(content=content, name="run_sql_query", tool_call_id=call_id)
        return ("updates", {"tools": {"messages": [message]}})

    events = events_of(
        ask_with(
            authed_client,
            connection,
            monkeypatch,
            [
                asks("1"),
                answers("1", "Columns: ['name', 'qty']"),
                asks("2"),
                answers("2", f"{view_module.REPEATED_QUERY}: this exact query was already sent"),
            ],
        )
    )

    thread_id = events[0]["thread_id"]
    saved = [r.type for r in Result.objects.filter(thread_id=thread_id)]
    assert sorted(saved) == ["SQL_QUERY_RUN_RESULT", "SQL_QUERY_STRING"]
    assert len([e for e in events if e["type"] == "result"]) == 2
    # The repeat is still visible as a step of the run.
    assert len([e for e in events if e["type"] == "tool_start"]) == 2


@pytest.mark.django_db
def test_a_chart_drawn_by_the_server_is_sent_and_saved_like_any_chart(
    authed_client, connection, monkeypatch
):
    """A chart that comes with a query's result reaches the client as the chart tool's step."""
    query = AIMessage(
        content="",
        tool_calls=[
            {"name": "run_sql_query", "args": {"query": SQL, "for_chart": True}, "id": "1"}
        ],
    )
    chart = {"chartjs_json": '{"type": "line"}', "chart_type": "line", "title": "Stock"}
    rows = ToolMessage(
        content="Columns: ['name', 'qty']",
        name="run_sql_query",
        tool_call_id="1",
        artifact={"chart": chart},
    )

    events = events_of(
        ask_with(
            authed_client,
            connection,
            monkeypatch,
            [
                ("updates", {"agent": {"messages": [query]}}),
                ("updates", {"tools": {"messages": [rows]}}),
            ],
        )
    )

    names = [(e["type"], e.get("name")) for e in events if e["type"].startswith("tool_")]
    assert names == [
        ("tool_start", "run_sql_query"),
        ("tool_result", "run_sql_query"),
        ("tool_start", "generate_chart"),
        ("tool_result", "generate_chart"),
    ]
    started = next(e for e in events if e["type"] == "tool_start" and e["name"] == "generate_chart")
    assert started["args"] == {"chart_type": "line", "title": "Stock"}
    saved = {r.type: r for r in Result.objects.filter(thread_id=events[0]["thread_id"])}
    assert json.loads(saved["CHART_GENERATION_RESULT"].content)["chart_type"] == "line"
    assert saved["CHART_GENERATION_RESULT"].linked_id == saved["SQL_QUERY_RUN_RESULT"].id


def ask_with(client, connection, monkeypatch, events):
    use(monkeypatch, FakeGraph(events=events))
    return ask(client, connection)


@pytest.mark.django_db
def test_a_failed_query_is_shown_but_not_saved_as_a_result(authed_client, connection, monkeypatch):
    failed = ToolMessage(
        content="ERROR: DELETE is not allowed.", name="run_sql_query", tool_call_id="1"
    )
    use(monkeypatch, FakeGraph(events=[("updates", {"tools": {"messages": [failed]}})]))

    events = events_of(ask(authed_client, connection))

    assert [e["type"] for e in events][2] == "tool_result"
    assert not Result.objects.filter(type=Result.ResultType.SQL_QUERY_RUN_RESULT).exists()


@pytest.mark.django_db
def test_a_follow_up_question_continues_the_same_chat(authed_client, connection, user, monkeypatch):
    use(monkeypatch, FakeGraph())
    ChatSession.objects.create(user=user, thread_id="t1", title="Earlier", connection=connection)

    response = authed_client.post(URL, {"query": "And now?", "thread_id": "t1"}, format="json")
    types = [e["type"] for e in events_of(response)]

    # No new chat and no new title on a later turn.
    assert "thread_created" not in types and "title" not in types
    assert types[0] == "run_started" and types[-1] == "done"
    assert ChatSession.objects.get(thread_id="t1").title == "Earlier"


@pytest.mark.django_db
def test_a_second_request_on_the_same_chat_is_refused(authed_client, connection, user, monkeypatch):
    use(monkeypatch, FakeGraph())
    ChatSession.objects.create(user=user, thread_id="t1", title="Busy", connection=connection)
    run_registry.register(run_id="first-run", user_id=str(user.id), agent="sql", thread_id="t1")

    response = authed_client.post(URL, {"query": "Again?", "thread_id": "t1"}, format="json")

    assert response.status_code == 409
    assert response.json()["run_id"] == "first-run"


@pytest.mark.django_db
def test_cancelling_stops_the_stream_and_keeps_the_chat(
    authed_client, connection, user, monkeypatch
):
    def cancel_current_run():
        for handle in list(run_registry._RUNS.values()):
            run_registry.cancel(handle.run_id)

    use(monkeypatch, FakeGraph(on_event=cancel_current_run))

    events = events_of(ask(authed_client, connection))

    assert [e["type"] for e in events] == ["thread_created", "run_started", "cancelled"]
    assert events[2]["run_id"] == events[1]["run_id"]
    # A cancelled first turn keeps its chat so the user can retry in it.
    assert ChatSession.objects.filter(thread_id=events[0]["thread_id"]).exists()
    assert run_registry.find_by_thread(str(user.id), "sql", events[0]["thread_id"]) is None


@pytest.mark.django_db
def test_a_failure_is_reported_as_a_classified_error(authed_client, connection, user, monkeypatch):
    use(monkeypatch, FakeGraph(fail=RuntimeError("secret internal detail")))

    events = events_of(ask(authed_client, connection))

    error = events[-1]
    assert error["type"] == "error"
    assert error["code"] == "INTERNAL"
    assert error["run_id"] == events[1]["run_id"]
    assert set(error) >= {"message", "retryable", "retry_after_seconds"}
    assert "secret internal detail" not in json.dumps(error)
    # The empty chat from the failed first turn is removed, and the run released.
    assert not ChatSession.objects.filter(thread_id=events[0]["thread_id"]).exists()
    assert run_registry.find_by_thread(str(user.id), "sql", events[0]["thread_id"]) is None


@pytest.mark.django_db
def test_an_unknown_model_falls_back_to_the_default(authed_client, connection, monkeypatch):
    graph = use(monkeypatch, FakeGraph())

    events_of(ask(authed_client, connection, model="not-a-real-model"))
    assert graph.context.model == TEST_DEFAULT_MODEL

    events_of(ask(authed_client, connection, model=TEST_OTHER_MODEL))
    assert graph.context.model == TEST_OTHER_MODEL

    # A client from before model references sends the bare model id.
    events_of(ask(authed_client, connection, model=TEST_MODELS[1]))
    assert graph.context.model == TEST_OTHER_MODEL


@pytest.mark.django_db
@pytest.mark.no_models
def test_a_request_is_refused_when_no_model_is_set_up(authed_client, connection, monkeypatch):
    graph = use(monkeypatch, FakeGraph())

    response = ask(authed_client, connection)

    assert response.status_code == 503
    assert "No model is set up" in response.json()["error"]
    assert graph.context is None  # the agent never started


@pytest.mark.django_db
def test_requests_the_agent_cannot_serve_are_rejected_before_a_run_starts(
    authed_client, connection, monkeypatch
):
    use(monkeypatch, FakeGraph())
    other = get_user_model().objects.create_user(
        email="other@example.com",
        password="other-pass-12345",  # pragma: allowlist secret
    )
    theirs = Connection.objects.create(
        user=other, dsn="sqlite:///theirs.sqlite", database="x", name="Theirs", type="sqlite"
    )
    ChatSession.objects.create(user=other, thread_id="their-thread", title="x", connection=theirs)

    def post(body):
        return authed_client.post(URL, body, format="json").status_code

    assert post({"connection_id": str(connection.id)}) == 400  # no question
    assert post({"query": "Hi"}) == 400  # no chat and no connection
    assert post({"query": "Hi", "connection_id": str(theirs.id)}) == 404
    assert post({"query": "Hi", "thread_id": "their-thread"}) == 404
    assert not run_registry._RUNS
    assert ChatSession.objects.count() == 1

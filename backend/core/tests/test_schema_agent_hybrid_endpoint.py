"""The hybrid schema agent endpoint: what it streams, what it saves, run control.

This is the design the client uses, at /api/schema-agent/. The compiled graph
is replaced by a fake that replays scripted events, so no model is called.
"""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest
from django.contrib.auth import get_user_model
from langchain_core.messages import AIMessage, AIMessageChunk

from core import schema_agent_hybrid as view_module
from core.models import SchemaProject
from core.services import run_registry

URL = "/api/schema-agent/"
SLUG = "library-project"
SCHEMA = {"tables": [{"name": "books", "columns": [{"name": "id", "type": "int"}]}]}
SQL = "CREATE TABLE books (id INT);"
SEED = "INSERT INTO books VALUES (1);"
REPLY = "Here is a schema for a library."


def scripted_run():
    """One full turn: plan, design the schema, write the SQL, then reply."""
    return [
        ("updates", {"route": {"intent": "generate"}}),
        ("updates", {"gen_schema": {"schema": SCHEMA}}),
        ("updates", {"gen_sql": {"sql": SQL, "seed_data": SEED}}),
        # Tokens from nodes other than `respond` must not reach the client.
        ("messages", (AIMessageChunk(content="hidden"), {"langgraph_node": "gen_schema"})),
        ("messages", (AIMessageChunk(content=REPLY), {"langgraph_node": "respond"})),
    ]


class FakeGraph:
    """Stands in for the compiled graph: replays scripted events."""

    def __init__(self, events=None, state=None, on_event=None, fail=None):
        self.events = scripted_run() if events is None else events
        self.state = state or {}
        self.on_event = on_event
        self.fail = fail
        self.initial = None

    def stream(self, initial, *_args, **_kwargs):
        self.initial = initial
        if self.fail:
            raise self.fail
        for event in self.events:
            if self.on_event:
                self.on_event()
            yield event

    def get_state(self, _config):
        # Before the run there is no saved state; after it, whatever was scripted.
        values = dict(self.state) if self.initial is not None else {}
        values.setdefault("messages", [AIMessage(content=REPLY)])
        return SimpleNamespace(values=values)

    def update_state(self, *_args, **_kwargs):
        pass


@pytest.fixture(autouse=True)
def isolate(monkeypatch):
    """No model, memory or search calls; start each test with no runs in flight."""
    monkeypatch.setattr(view_module, "generate_chat_title", lambda _text: "Library schema")
    monkeypatch.setattr("core.utils.generate_project_title", lambda _schema: None)
    monkeypatch.setattr(view_module.ltm, "extract_and_store", lambda *a, **k: None)
    monkeypatch.setattr(view_module.pg_checkpointer, "delete_thread", lambda *_a: None)
    monkeypatch.setattr("core.services.search_index.reindex_thread", lambda *a, **k: None)
    run_registry._RUNS.clear()
    run_registry._BY_THREAD.clear()
    yield
    run_registry._RUNS.clear()
    run_registry._BY_THREAD.clear()


def use(monkeypatch, graph):
    monkeypatch.setattr(view_module, "schema_agent_hybrid", graph)
    return graph


def events_of(response) -> list[dict]:
    body = b"".join(response.streaming_content).decode()
    return [json.loads(line[6:]) for line in body.split("\n\n") if line.startswith("data: ")]


def ask(client, query="Design a library", slug=SLUG):
    return client.post(URL, {"query": query, "thread_id": slug}, format="json")


@pytest.mark.django_db
def test_a_first_request_streams_progress_artifacts_and_the_reply(authed_client, monkeypatch):
    use(monkeypatch, FakeGraph())

    events = events_of(ask(authed_client))

    assert [e["type"] for e in events] == [
        "thread_created",
        "run_started",
        "node_start",
        "node_start",
        "result",
        "node_start",
        "result",
        "token",
        "done",
        "title",
    ]
    assert [e["node"] for e in events if e["type"] == "node_start"] == [
        "route",
        "gen_schema",
        "gen_sql",
    ]
    schema_event, sql_event = (e for e in events if e["type"] == "result")
    assert schema_event["result_type"] == "SCHEMA"
    assert json.loads(schema_event["content"]["schema_table"]) == SCHEMA
    assert sql_event["content"] == {"sql_table": SQL, "sql_seed_data": SEED}
    assert [e["text"] for e in events if e["type"] == "token"] == [REPLY]
    assert events[-2]["text"] == REPLY
    assert events[-1] == {"type": "title", "slug": SLUG, "title": "Library schema"}


@pytest.mark.django_db
def test_a_turn_saves_the_schema_sql_and_title_on_the_project(authed_client, user, monkeypatch):
    use(monkeypatch, FakeGraph())

    events_of(ask(authed_client))

    project = SchemaProject.objects.get(slug=SLUG)
    assert project.user == user
    assert json.loads(project.schema_json) == SCHEMA
    assert (project.sql_json, project.seed_json) == (SQL, SEED)
    assert project.name == "Library schema"
    assert run_registry.find_by_thread(str(user.id), "schema", SLUG) is None


@pytest.mark.django_db
def test_a_reply_without_new_artifacts_keeps_what_the_project_has(authed_client, user, monkeypatch):
    SchemaProject.objects.create(
        slug=SLUG, user=user, name="Library", schema_json=json.dumps(SCHEMA), sql_json=SQL
    )
    reply_only = [("messages", (AIMessageChunk(content="Sure."), {"langgraph_node": "respond"}))]
    graph = use(monkeypatch, FakeGraph(events=reply_only))

    events = events_of(ask(authed_client, query="Thanks"))

    assert [e["type"] for e in events] == ["run_started", "token", "done"]
    project = SchemaProject.objects.get(slug=SLUG)
    assert json.loads(project.schema_json) == SCHEMA
    assert (project.sql_json, project.name) == (SQL, "Library")
    # The saved schema is handed to the graph so it can refine it.
    assert graph.initial["schema"] == SCHEMA


@pytest.mark.django_db
def test_a_second_request_on_the_same_project_is_refused(authed_client, user, monkeypatch):
    use(monkeypatch, FakeGraph())
    run_registry.register(run_id="first-run", user_id=str(user.id), agent="schema", thread_id=SLUG)

    response = ask(authed_client)

    assert response.status_code == 409
    assert response.json()["run_id"] == "first-run"
    assert not SchemaProject.objects.filter(slug=SLUG).exists()


@pytest.mark.django_db
def test_cancelling_stops_the_run_and_keeps_the_project(authed_client, user, monkeypatch):
    def cancel_current_run():
        handle = run_registry.find_by_thread(str(user.id), "schema", SLUG)
        run_registry.cancel(handle.run_id)

    use(monkeypatch, FakeGraph(on_event=cancel_current_run))

    events = events_of(ask(authed_client))

    assert [e["type"] for e in events] == ["thread_created", "run_started", "cancelled"]
    assert events[2]["run_id"] == events[1]["run_id"]
    project = SchemaProject.objects.get(slug=SLUG)
    assert not project.schema_json
    assert run_registry.find_by_thread(str(user.id), "schema", SLUG) is None


@pytest.mark.django_db
def test_a_failure_is_reported_as_a_classified_error(authed_client, user, monkeypatch):
    use(monkeypatch, FakeGraph(fail=RuntimeError("secret internal detail")))

    events = events_of(ask(authed_client))

    error = events[-1]
    assert error["type"] == "error"
    assert error["code"] == "INTERNAL"
    assert error["run_id"] == events[1]["run_id"]
    assert set(error) >= {"message", "retryable", "retry_after_seconds"}
    assert "secret internal detail" not in json.dumps(error)
    # The empty project from the failed first turn is removed.
    assert not SchemaProject.objects.filter(slug=SLUG).exists()
    assert run_registry.find_by_thread(str(user.id), "schema", SLUG) is None


@pytest.mark.django_db
def test_another_users_project_is_refused_and_not_left_locked(authed_client, user, monkeypatch):
    use(monkeypatch, FakeGraph())
    owner = get_user_model().objects.create_user(
        email="owner@example.com",
        password="testpass123",  # pragma: allowlist secret
    )
    SchemaProject.objects.create(slug=SLUG, user=owner)

    response = ask(authed_client)

    assert response.status_code == 403
    assert run_registry.find_by_thread(str(user.id), "schema", SLUG) is None


@pytest.mark.django_db
def test_a_request_without_a_question_is_rejected(authed_client, monkeypatch):
    use(monkeypatch, FakeGraph())

    response = authed_client.post(URL, {"thread_id": SLUG}, format="json")

    assert response.status_code == 400
    assert not run_registry._RUNS


@pytest.mark.django_db
def test_a_reply_streamed_as_content_blocks_reaches_the_client_as_text(authed_client, monkeypatch):
    """Some providers stream a list of blocks instead of a string."""
    blocks = [
        (
            "messages",
            (
                AIMessageChunk(content=[{"type": "text", "text": "Here is "}]),
                {"langgraph_node": "respond"},
            ),
        ),
        (
            "messages",
            (
                AIMessageChunk(content=[{"type": "text", "text": "your schema.", "index": 0}]),
                {"langgraph_node": "respond"},
            ),
        ),
    ]
    state = {"messages": [AIMessage(content=[{"type": "text", "text": "Here is your schema."}])]}
    use(monkeypatch, FakeGraph(events=blocks, state=state))

    events = events_of(ask(authed_client))

    tokens = [e["text"] for e in events if e["type"] == "token"]
    assert tokens == ["Here is ", "your schema."]
    done = next(e for e in events if e["type"] == "done")
    assert done["text"] == "Here is your schema."

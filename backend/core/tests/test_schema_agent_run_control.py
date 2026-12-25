"""Run control and error reporting on the agentic schema agent endpoint.

The graph is replaced by a fake, so no model is called. The view is invoked
directly because this design is not routed.
"""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest
from django.contrib.auth import get_user_model
from langchain_core.messages import AIMessage, AIMessageChunk
from rest_framework.test import APIRequestFactory, force_authenticate

from core import schema_agent as view_module
from core.models import SchemaProject
from core.schema_agent import SchemaAgent
from core.services import run_registry

SLUG = "project-under-test"


class FakeGraph:
    """Stands in for the compiled graph: replays scripted events."""

    def __init__(self, events=(), reply="Here is your schema.", on_event=None, fail=None):
        self.events = list(events) or [
            ("messages", (AIMessageChunk(content=reply), {"langgraph_node": "agent"}))
        ]
        self.reply = reply
        self.on_event = on_event
        self.fail = fail
        self.repaired = False

    def stream(self, *_args, **_kwargs):
        if self.fail:
            raise self.fail
        for event in self.events:
            if self.on_event:
                self.on_event()
            yield event

    def get_state(self, _config):
        return SimpleNamespace(values={"messages": [AIMessage(content=self.reply)]})

    def update_state(self, *_args, **_kwargs):
        self.repaired = True


@pytest.fixture(autouse=True)
def isolate(monkeypatch):
    """No model, memory or search calls; start each test with no runs in flight."""
    monkeypatch.setattr(view_module, "generate_chat_title", lambda _text: "A title")
    monkeypatch.setattr(view_module.ltm, "extract_and_store", lambda *a, **k: None)
    monkeypatch.setattr(view_module.pg_checkpointer, "delete_thread", lambda *_a: None)
    monkeypatch.setattr("core.services.search_index.reindex_thread", lambda *a, **k: None)
    run_registry._RUNS.clear()
    run_registry._BY_THREAD.clear()
    yield
    run_registry._RUNS.clear()
    run_registry._BY_THREAD.clear()


def post(user, monkeypatch, graph, slug=SLUG):
    monkeypatch.setattr(view_module, "schema_agent", graph)
    request = APIRequestFactory().post(
        "/api/schema-agent/", {"query": "Design a library", "thread_id": slug}, format="json"
    )
    force_authenticate(request, user=user)
    return SchemaAgent.as_view()(request)


def events_of(response) -> list[dict]:
    body = b"".join(response.streaming_content).decode()
    return [json.loads(line[6:]) for line in body.split("\n\n") if line.startswith("data: ")]


@pytest.mark.django_db
def test_a_run_announces_its_id_and_is_released_when_done(user, monkeypatch):
    events = events_of(post(user, monkeypatch, FakeGraph()))

    types = [e["type"] for e in events]
    assert types == ["thread_created", "run_started", "token", "done", "title"]
    assert events[1]["run_id"]
    assert run_registry.find_by_thread(str(user.id), "schema", SLUG) is None


@pytest.mark.django_db
def test_a_second_request_on_the_same_project_is_refused(user, monkeypatch):
    run_registry.register(run_id="first-run", user_id=str(user.id), agent="schema", thread_id=SLUG)

    response = post(user, monkeypatch, FakeGraph())

    assert response.status_code == 409
    assert response.data["run_id"] == "first-run"
    assert not SchemaProject.objects.filter(slug=SLUG).exists()


@pytest.mark.django_db
def test_cancelling_stops_the_run_and_keeps_the_project(user, monkeypatch):
    def cancel_current_run():
        handle = run_registry.find_by_thread(str(user.id), "schema", SLUG)
        run_registry.cancel(handle.run_id)

    graph = FakeGraph(on_event=cancel_current_run)
    events = events_of(post(user, monkeypatch, graph))

    types = [e["type"] for e in events]
    assert types == ["thread_created", "run_started", "cancelled"]
    assert events[2]["run_id"] == events[1]["run_id"]
    # A cancelled first turn keeps its project so the user can retry on it.
    assert SchemaProject.objects.filter(slug=SLUG).exists()
    assert run_registry.find_by_thread(str(user.id), "schema", SLUG) is None


@pytest.mark.django_db
def test_a_failure_is_reported_as_a_classified_error(user, monkeypatch):
    graph = FakeGraph(fail=RuntimeError("secret internal detail"))
    events = events_of(post(user, monkeypatch, graph))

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
def test_a_refused_project_does_not_leave_the_thread_locked(user, monkeypatch):
    owner = get_user_model().objects.create_user(
        email="owner@example.com",
        password="testpass123",  # pragma: allowlist secret
    )
    SchemaProject.objects.create(slug=SLUG, user=owner)

    response = post(user, monkeypatch, FakeGraph())

    assert response.status_code == 403
    assert run_registry.find_by_thread(str(user.id), "schema", SLUG) is None

"""Memory routes: a user listing and curating what the agents remember.

The Postgres vector store is replaced by LangGraph's in-memory store, so no
embedding call is made.
"""

from __future__ import annotations

import pytest
from django.contrib.auth import get_user_model
from langgraph.store.memory import InMemoryStore
from rest_framework.test import APIClient

from core.services import memory as ltm

URL = "/api/memories/"


@pytest.fixture(autouse=True)
def store(monkeypatch):
    fake = InMemoryStore()
    monkeypatch.setattr(ltm, "store", fake)
    return fake


@pytest.fixture
def other_client(db):
    other = get_user_model().objects.create_user(
        email="other@example.com",
        password="other-pass-12345",  # pragma: allowlist secret
    )
    client = APIClient()
    client.force_authenticate(user=other)
    return client


def add(client, content, **extra):
    return client.post(URL, {"content": content, **extra}, format="json")


@pytest.mark.django_db
def test_a_user_can_add_and_list_memories(authed_client):
    created = add(authed_client, "  Prefers totals in euros  ", category="preference")

    assert created.status_code == 201
    memory = created.json()["memory"]
    assert (memory["content"], memory["category"], memory["source"]) == (
        "Prefers totals in euros",
        "preference",
        "user",
    )
    assert authed_client.get(URL).json()["memories"] == [memory]


@pytest.mark.django_db
def test_empty_content_is_rejected(authed_client):
    assert add(authed_client, "   ").status_code == 400
    assert authed_client.get(URL).json()["memories"] == []


@pytest.mark.django_db
def test_something_that_looks_like_a_credential_is_not_stored(authed_client):
    response = add(authed_client, "my api key is sk-abcdefghijklmnopqrstuvwxyz123456")

    assert response.status_code == 400
    assert authed_client.get(URL).json()["memories"] == []


@pytest.mark.django_db
def test_a_user_can_edit_and_delete_their_memory(authed_client):
    memory_id = add(authed_client, "Works in sales").json()["memory"]["id"]

    edited = authed_client.patch(
        f"{URL}{memory_id}/", {"content": "Works in finance"}, format="json"
    )
    assert edited.json()["memory"]["content"] == "Works in finance"
    assert (
        authed_client.patch(f"{URL}{memory_id}/", {"content": ""}, format="json").status_code == 400
    )

    assert authed_client.delete(f"{URL}{memory_id}/").status_code == 204
    assert authed_client.get(URL).json()["memories"] == []
    assert authed_client.delete(f"{URL}{memory_id}/").status_code == 404


@pytest.mark.django_db
def test_memories_are_private_to_their_owner(authed_client, other_client):
    memory_id = add(authed_client, "Works in sales").json()["memory"]["id"]

    assert other_client.get(URL).json()["memories"] == []
    assert (
        other_client.patch(f"{URL}{memory_id}/", {"content": "Hijacked"}, format="json").status_code
        == 404
    )
    assert other_client.delete(f"{URL}{memory_id}/").status_code == 404
    assert authed_client.get(URL).json()["memories"][0]["content"] == "Works in sales"

"""Deleting a chat also clears its saved agent conversation.

The chat views reach the SQL agent's checkpointer through
`chat_views._chat_checkpointer`; it is replaced here so no agent is loaded.
"""

from __future__ import annotations

import pytest

from core import chat_views
from core.models import ChatSession


class RecordingCheckpointer:
    def __init__(self):
        self.deleted: list[str] = []

    def delete_thread(self, thread_id: str) -> None:
        self.deleted.append(thread_id)


@pytest.fixture
def checkpointer(monkeypatch):
    recorder = RecordingCheckpointer()
    monkeypatch.setattr(chat_views, "_chat_checkpointer", lambda: recorder)
    return recorder


@pytest.mark.django_db
def test_deleting_a_chat_clears_its_conversation(authed_client, user, checkpointer):
    ChatSession.objects.create(user=user, thread_id="thread-1", title="A chat")

    response = authed_client.delete("/api/threads/thread-1/")

    assert response.status_code < 300
    assert checkpointer.deleted == ["thread-1"]
    assert not ChatSession.objects.filter(thread_id="thread-1").exists()


@pytest.mark.django_db
def test_bulk_delete_clears_only_non_starred_chats(authed_client, user, checkpointer):
    ChatSession.objects.create(user=user, thread_id="keep", title="Starred", is_starred=True)
    ChatSession.objects.create(user=user, thread_id="drop", title="Plain")

    response = authed_client.delete("/api/cleanup/non-starred/")

    assert response.status_code < 300
    assert checkpointer.deleted == ["drop"]
    assert list(ChatSession.objects.values_list("thread_id", flat=True)) == ["keep"]


def test_the_chat_checkpointer_is_the_sql_agents():
    from core.sql_agent import _checkpointer

    assert chat_views._chat_checkpointer() is _checkpointer

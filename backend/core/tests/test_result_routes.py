"""The saved-result routes act only on results in the caller's own chats.

A `Result` row has a thread id and no user, so its owner is the user of the
chat with that thread. The database used here is a small SQLite file; no agent
or model is involved.
"""

from __future__ import annotations

import json
import sqlite3

import pytest
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient

from core.models import ChatSession, Connection, Result

SQL = "SELECT name, qty FROM items ORDER BY name"


@pytest.fixture
def owner_chat(user, tmp_path):
    """A chat of `user` on a SQLite database, with one saved query and one chart."""
    path = tmp_path / "shop.sqlite"
    with sqlite3.connect(path) as db:
        db.execute("CREATE TABLE items (name TEXT, qty INTEGER)")
        db.executemany("INSERT INTO items VALUES (?, ?)", [("apple", 3), ("pear", 5)])
    connection = Connection.objects.create(
        user=user,
        dsn=f"sqlite:///{path}",
        database="shop",
        name="Shop",
        type=Connection.ConnectionType.SQLITE,
        dialect="sqlite",
    )
    chat = ChatSession.objects.create(
        user=user, thread_id="owner-thread", title="Shop", connection=connection
    )
    sql = Result.objects.create(
        thread_id=chat.thread_id,
        type=Result.ResultType.SQL_QUERY_STRING,
        content=json.dumps({"sql": SQL, "for_chart": False}),
    )
    chart = Result.objects.create(
        thread_id=chat.thread_id,
        type=Result.ResultType.CHART_GENERATION_RESULT,
        content=json.dumps({"chartjs_json": "{}"}),
        linked_id=sql.id,
    )
    return {"chat": chat, "sql": sql, "chart": chart}


@pytest.fixture
def other_client(db):
    """A signed-in user who owns none of the data above."""
    other = get_user_model().objects.create_user(
        email="other@example.com",
        password="other-pass-12345",  # pragma: allowlist secret
    )
    client = APIClient()
    client.force_authenticate(user=other)
    return client


@pytest.mark.django_db
def test_owner_can_export_a_saved_query_as_csv(authed_client, owner_chat):
    response = authed_client.get(f"/api/result/{owner_chat['sql'].id}/export-csv/")

    assert response.status_code == 200
    body = b"".join(response.streaming_content).decode()
    assert body.splitlines() == ["name,qty", "apple,3", "pear,5"]


@pytest.mark.django_db
def test_another_user_cannot_export_the_query(other_client, owner_chat):
    response = other_client.get(f"/api/result/{owner_chat['sql'].id}/export-csv/")

    assert response.status_code == 404


@pytest.mark.django_db
def test_another_user_cannot_edit_the_saved_query(other_client, owner_chat):
    response = other_client.patch(
        f"/api/result/sql/{owner_chat['sql'].id}/", {"sql": "SELECT 1"}, format="json"
    )

    assert response.status_code == 404
    owner_chat["sql"].refresh_from_db()
    assert json.loads(owner_chat["sql"].content)["sql"] == SQL


@pytest.mark.django_db
def test_owner_can_edit_the_saved_query(authed_client, owner_chat):
    response = authed_client.patch(
        f"/api/result/sql/{owner_chat['sql'].id}/", {"sql": "SELECT 1"}, format="json"
    )

    assert response.status_code == 200
    owner_chat["sql"].refresh_from_db()
    assert json.loads(owner_chat["sql"].content)["sql"] == "SELECT 1"


@pytest.mark.django_db
def test_another_user_cannot_refresh_the_chart(other_client, owner_chat):
    response = other_client.patch(f"/api/result/chart/{owner_chat['chart'].id}/refresh/")

    assert response.status_code == 404
    assert response.json() == {"error": "Chart result not found"}


@pytest.mark.django_db
def test_another_user_cannot_list_or_query_the_chat(other_client, owner_chat):
    listing = other_client.get("/api/conversation/owner-thread/results/")
    run = other_client.post("/api/conversation/owner-thread/run-sql/", {"sql": SQL}, format="json")

    assert listing.status_code == 404
    assert run.status_code == 404


@pytest.mark.django_db
def test_run_sql_returns_rows_and_refuses_writes(authed_client, owner_chat):
    read = authed_client.post(
        "/api/conversation/owner-thread/run-sql/", {"sql": SQL}, format="json"
    )
    write = authed_client.post(
        "/api/conversation/owner-thread/run-sql/", {"sql": "DELETE FROM items"}, format="json"
    )

    assert read.json()["data"]["rows"] == [["apple", 3], ["pear", 5]]
    assert write.status_code == 400
    assert authed_client.post(
        "/api/conversation/owner-thread/run-sql/", {"sql": SQL}, format="json"
    ).json()["data"]["rows"] == [["apple", 3], ["pear", 5]]


@pytest.mark.django_db
@pytest.mark.parametrize(
    "path", ["/api/sql-conversation/", "/api/conversation/owner-thread/query/"]
)
def test_the_old_agent_routes_are_gone(authed_client, path):
    assert authed_client.post(path, {}, format="json").status_code == 404


@pytest.mark.django_db
def test_csv_export_keeps_long_values_in_full(authed_client, owner_chat, tmp_path):
    long_name = "x" * 300
    with sqlite3.connect(tmp_path / "shop.sqlite") as db:
        db.execute("INSERT INTO items VALUES (?, 1)", (long_name,))

    response = authed_client.get(f"/api/result/{owner_chat['sql'].id}/export-csv/")

    body = b"".join(response.streaming_content).decode()
    assert f"{long_name},1" in body.splitlines()

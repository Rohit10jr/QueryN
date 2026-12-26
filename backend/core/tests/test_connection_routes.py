"""Connection routes: creating, listing, changing and removing connections.

Uploaded files are written to a temporary folder instead of `data/`, and every
database used is a small SQLite file, so nothing outside the test is touched.
"""

from __future__ import annotations

import sqlite3

import pytest
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from rest_framework.test import APIClient

from core.models import Connection
from core.services import connection as connection_service
from core.services.connection import ConnectionService


@pytest.fixture(autouse=True)
def data_dir(tmp_path, monkeypatch):
    """Send uploaded files to a temporary folder."""
    folder = tmp_path / "data"
    folder.mkdir()
    monkeypatch.setattr(connection_service, "DATA_DIR", folder)
    return folder


@pytest.fixture
def sqlite_file(tmp_path):
    path = tmp_path / "shop.sqlite"
    with sqlite3.connect(path) as db:
        db.execute("CREATE TABLE items (name TEXT, qty INTEGER)")
        db.execute("INSERT INTO items VALUES ('apple', 3)")
    return path


@pytest.fixture
def other_client(db):
    other = get_user_model().objects.create_user(
        email="other@example.com",
        password="other-pass-12345",  # pragma: allowlist secret
    )
    client = APIClient()
    client.force_authenticate(user=other)
    return client


def upload(client, name, content, file_type, label="Shop"):
    file = SimpleUploadedFile(name, content)
    return client.post(
        "/api/connect/file/", {"file": file, "type": file_type, "name": label}, format="multipart"
    )


def connect(client, path, name="Shop"):
    return client.post("/api/connect/", {"dsn": f"sqlite:///{path}", "name": name}, format="json")


# ── Creating ────────────────────────────────────────────────────────


@pytest.mark.django_db
def test_connecting_by_dsn_saves_the_connection_and_its_tables(authed_client, user, sqlite_file):
    response = connect(authed_client, sqlite_file)

    assert response.status_code == 201
    saved = Connection.objects.get(user=user)
    assert (saved.name, saved.dialect) == ("Shop", "sqlite")
    assert response.json()["data"]["id"] == str(saved.id)
    assert "items" in str(saved.options)


@pytest.mark.django_db
def test_the_same_database_cannot_be_connected_twice(authed_client, sqlite_file):
    connect(authed_client, sqlite_file)

    again = connect(authed_client, sqlite_file, name="Again")

    assert again.status_code == 400
    assert Connection.objects.count() == 1


@pytest.mark.django_db
def test_a_dsn_that_cannot_be_opened_is_rejected(authed_client):
    response = authed_client.post(
        "/api/connect/", {"dsn": "not-a-database-url", "name": "Broken"}, format="json"
    )

    assert response.status_code == 400
    assert not Connection.objects.exists()


@pytest.mark.django_db
def test_an_uploaded_csv_becomes_a_queryable_database(authed_client, user, data_dir):
    response = upload(authed_client, "sales.csv", b"city,total\nParis,10\nRome,7\n", "csv", "Sales")

    assert response.status_code == 201
    saved = Connection.objects.get(user=user)
    assert saved.type == "csv"
    # The file lands in the data folder and holds the rows.
    assert len(list(data_dir.iterdir())) == 1
    db = ConnectionService.get_sql_database(saved)
    assert db.run("SELECT city, total FROM sales ORDER BY city") == "[('Paris', 10), ('Rome', 7)]"


@pytest.mark.django_db
def test_an_uploaded_sqlite_file_is_saved(authed_client, user, sqlite_file):
    response = upload(authed_client, "shop.sqlite", sqlite_file.read_bytes(), "sqlite")

    assert response.status_code == 201
    assert Connection.objects.get(user=user).type == "sqlite"


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("name", "content", "file_type"),
    [
        ("notes.txt", b"hello", "csv"),  # wrong extension for the type
        ("shop.sqlite", b"this is not a database", "sqlite"),  # right name, wrong content
        ("data.json", b"{}", "json"),  # type that is not supported
    ],
)
def test_a_bad_upload_is_rejected_and_nothing_is_kept(
    authed_client, data_dir, name, content, file_type
):
    response = upload(authed_client, name, content, file_type)

    assert response.status_code == 400
    assert not Connection.objects.exists()
    assert list(data_dir.iterdir()) == []


@pytest.mark.django_db
def test_an_upload_needs_a_file_a_type_and_a_name(authed_client):
    response = authed_client.post("/api/connect/file/", {"type": "csv"}, format="multipart")

    assert response.status_code == 400


# ── Reading, changing, removing ─────────────────────────────────────


@pytest.fixture
def owned(authed_client, sqlite_file):
    return connect(authed_client, sqlite_file).json()["data"]["id"]


@pytest.mark.django_db
def test_a_user_sees_only_their_own_connections(authed_client, other_client, owned):
    mine = authed_client.get("/api/connections/").json()["data"]
    theirs = other_client.get("/api/connections/").json()["data"]

    assert [c["id"] for c in mine] == [owned]
    assert theirs == []


@pytest.mark.django_db
def test_another_user_cannot_read_change_refresh_or_delete_a_connection(other_client, owned):
    url = f"/api/connection/{owned}/"

    assert other_client.get(url).status_code == 404
    assert other_client.patch(url, {"name": "Taken"}, format="json").status_code == 404
    assert other_client.post(f"{url}refresh/").status_code == 404
    assert other_client.delete(url).status_code == 404
    assert Connection.objects.get(id=owned).name == "Shop"


@pytest.mark.django_db
def test_the_owner_can_rename_refresh_and_delete(authed_client, owned, sqlite_file):
    url = f"/api/connection/{owned}/"

    renamed = authed_client.patch(url, {"name": "Store"}, format="json")
    assert renamed.json()["data"]["name"] == "Store"

    with sqlite3.connect(sqlite_file) as db:
        db.execute("CREATE TABLE orders (id INTEGER)")
    refreshed = authed_client.post(f"{url}refresh/")
    assert refreshed.status_code == 200
    assert "orders" in str(refreshed.json()["data"]["options"])

    assert authed_client.delete(url).status_code == 204
    assert not Connection.objects.filter(id=owned).exists()


@pytest.mark.django_db
def test_restoring_samples_adds_them_once(authed_client, user):
    first = authed_client.post("/api/connections/restore-samples/")
    count = Connection.objects.filter(user=user, is_sample=True).count()
    second = authed_client.post("/api/connections/restore-samples/")

    assert first.status_code == 200 and second.status_code == 200
    assert count >= 1
    assert Connection.objects.filter(user=user, is_sample=True).count() == count

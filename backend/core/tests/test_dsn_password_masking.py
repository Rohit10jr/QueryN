"""A database password never leaves the server in a connection response.

The connection used is the test's own PostgreSQL database, because the rule is
about DSNs that carry a password and SQLite ones do not.
"""

from __future__ import annotations

import pytest
from django.db import connection as django_connection
from sqlalchemy.engine import URL, make_url

from core.models import Connection
from core.services.connection import ConnectionError, mask_dsn, restore_password

SAVED = "postgresql://bob:s3cret@db.example.com:5432/shop"  # pragma: allowlist secret


# ── The two helpers ─────────────────────────────────────────────────


def test_the_mask_replaces_only_the_password():
    assert mask_dsn(SAVED) == "postgresql://bob:***@db.example.com:5432/shop"
    assert mask_dsn("sqlite:////data/shop.sqlite") == "sqlite:////data/shop.sqlite"
    assert mask_dsn("not a url") == "not a url"


def test_an_edit_that_keeps_the_mask_keeps_the_saved_password():
    edited = "postgresql://bob:***@db.example.com:5432/warehouse"

    assert (
        restore_password(edited, SAVED) == "postgresql://bob:s3cret@db.example.com:5432/warehouse"
    )


def test_a_newly_typed_password_is_used_as_given():
    edited = "postgresql://bob:n3w@other.example.com:5432/shop"  # pragma: allowlist secret

    assert restore_password(edited, SAVED) == edited


@pytest.mark.parametrize(
    "edited",
    [
        "postgresql://bob:***@evil.example.com:5432/shop",  # another host
        "postgresql://bob:***@db.example.com:6543/shop",  # another port
        "postgresql://eve:***@db.example.com:5432/shop",  # another user
    ],
)
def test_the_saved_password_is_not_sent_to_a_different_server_or_user(edited):
    with pytest.raises(ConnectionError):
        restore_password(edited, SAVED)


# ── Through the API ─────────────────────────────────────────────────


@pytest.fixture
def pg_dsn():
    """DSN of the test database, password included."""
    s = django_connection.settings_dict
    return URL.create(
        "postgresql+psycopg",
        username=s["USER"],
        password=s["PASSWORD"],
        host=s["HOST"] or "localhost",
        port=int(s["PORT"] or 5432),
        database=s["NAME"],
    ).render_as_string(hide_password=False)


@pytest.fixture
def password(pg_dsn):
    value = make_url(pg_dsn).password
    assert value, "the test database needs a password for these tests to mean anything"
    return value


def returned_passwords(response) -> list:
    """The password part of every DSN in a response."""
    data = response.json()["data"]
    return [make_url(c["dsn"]).password for c in (data if isinstance(data, list) else [data])]


@pytest.mark.django_db
def test_creating_listing_and_reading_never_return_the_password(authed_client, pg_dsn, password):
    created = authed_client.post("/api/connect/", {"dsn": pg_dsn, "name": "Main"}, format="json")
    assert created.status_code == 201
    connection_id = created.json()["data"]["id"]

    responses = [
        created,
        authed_client.get("/api/connections/"),
        authed_client.get(f"/api/connection/{connection_id}/"),
        authed_client.post(f"/api/connection/{connection_id}/refresh/"),
        authed_client.patch(
            f"/api/connection/{connection_id}/", {"name": "Renamed"}, format="json"
        ),
    ]

    for response in responses:
        assert response.status_code < 300
        assert returned_passwords(response) == ["***"]
    # The server still holds the real one.
    assert make_url(Connection.objects.get(id=connection_id).dsn).password == password


@pytest.mark.django_db
def test_saving_the_masked_dsn_back_keeps_the_connection_working(authed_client, pg_dsn, password):
    created = authed_client.post("/api/connect/", {"dsn": pg_dsn, "name": "Main"}, format="json")
    data = created.json()["data"]

    response = authed_client.patch(
        f"/api/connection/{data['id']}/", {"dsn": data["dsn"]}, format="json"
    )

    assert response.status_code == 200
    assert returned_passwords(response) == ["***"]
    assert make_url(Connection.objects.get(id=data["id"]).dsn).password == password


@pytest.mark.django_db
def test_pointing_a_masked_dsn_at_another_host_is_refused(authed_client, pg_dsn, password):
    created = authed_client.post("/api/connect/", {"dsn": pg_dsn, "name": "Main"}, format="json")
    data = created.json()["data"]
    elsewhere = (
        make_url(data["dsn"])
        .set(host="elsewhere.example.com")
        .render_as_string(hide_password=False)
    )

    response = authed_client.patch(
        f"/api/connection/{data['id']}/", {"dsn": elsewhere}, format="json"
    )

    assert response.status_code == 400
    assert "password again" in response.json()["error"]
    assert Connection.objects.get(id=data["id"]).dsn == make_url(pg_dsn).render_as_string(
        hide_password=False
    )

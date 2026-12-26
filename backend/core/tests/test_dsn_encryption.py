"""Saved connection strings are encrypted in the database.

`connection.dsn` reads as plain text in Python; these tests look at the column
as it is stored. Keys are generated per test.
"""

from __future__ import annotations

import sqlite3
from io import StringIO

import pytest
from cryptography.fernet import Fernet
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import connection as django_connection

from core.checks import dsn_encryption_key_is_set
from core.fields import ENCRYPTED_PREFIX, DSNDecryptionError, dsn_fingerprint
from core.models import Connection
from core.services.connection import ConnectionService

DSN = "postgresql://bob:s3cret@db.example.com:5432/shop"  # pragma: allowlist secret


def new_key() -> str:
    return Fernet.generate_key().decode()


@pytest.fixture
def key(settings):
    settings.DSN_ENCRYPTION_KEY = new_key()
    return settings.DSN_ENCRYPTION_KEY


@pytest.fixture
def no_key(settings):
    settings.DSN_ENCRYPTION_KEY = ""


def stored(connection_id) -> str:
    """The DSN column exactly as it is in the database."""
    with django_connection.cursor() as cursor:
        cursor.execute("SELECT dsn FROM core_connection WHERE id = %s", [connection_id])
        return cursor.fetchone()[0]


def save(user, dsn=DSN, name="Shop") -> Connection:
    return Connection.objects.create(
        user=user, dsn=dsn, database="shop", name=name, type="postgres"
    )


def run(*args) -> str:
    out = StringIO()
    call_command("encrypt_dsns", *args, stdout=out)
    return out.getvalue()


# ── Reading and writing ─────────────────────────────────────────────


@pytest.mark.django_db
def test_with_a_key_the_dsn_is_stored_encrypted_and_read_back_plain(user, key):
    saved = save(user)

    raw = stored(saved.id)
    assert raw.startswith(ENCRYPTED_PREFIX)
    assert "s3cret" not in raw and "db.example.com" not in raw
    assert Connection.objects.get(id=saved.id).dsn == DSN


@pytest.mark.django_db
def test_without_a_key_the_dsn_is_stored_as_before(user, no_key):
    saved = save(user)

    assert stored(saved.id) == DSN
    assert Connection.objects.get(id=saved.id).dsn == DSN


@pytest.mark.django_db
def test_rows_saved_before_the_key_was_set_stay_readable(user, settings, no_key):
    saved = save(user)
    settings.DSN_ENCRYPTION_KEY = new_key()

    assert Connection.objects.get(id=saved.id).dsn == DSN


@pytest.mark.django_db
def test_a_wrong_or_missing_key_fails_loudly_instead_of_returning_garbage(user, settings, key):
    saved = save(user)

    settings.DSN_ENCRYPTION_KEY = new_key()
    with pytest.raises(DSNDecryptionError):
        Connection.objects.get(id=saved.id)

    settings.DSN_ENCRYPTION_KEY = ""
    with pytest.raises(DSNDecryptionError):
        Connection.objects.get(id=saved.id)


@pytest.mark.django_db
def test_an_old_key_listed_second_still_reads_its_rows(user, settings, key):
    saved = save(user)

    settings.DSN_ENCRYPTION_KEY = f"{new_key()},{key}"

    assert Connection.objects.get(id=saved.id).dsn == DSN


@pytest.mark.django_db
def test_an_encrypted_connection_can_still_be_opened_and_queried(user, key, tmp_path):
    path = tmp_path / "shop.sqlite"
    with sqlite3.connect(path) as db:
        db.execute("CREATE TABLE items (name TEXT)")
        db.execute("INSERT INTO items VALUES ('apple')")
    saved = save(user, dsn=f"sqlite:///{path}")
    assert stored(saved.id).startswith(ENCRYPTED_PREFIX)

    database = ConnectionService.get_sql_database(Connection.objects.get(id=saved.id))

    assert database.run("SELECT name FROM items") == "[('apple',)]"


# ── Comparing DSNs ──────────────────────────────────────────────────


@pytest.mark.django_db
def test_the_same_database_still_cannot_be_added_twice(authed_client, key, tmp_path):
    path = tmp_path / "shop.sqlite"
    sqlite3.connect(path).close()
    body = {"dsn": f"sqlite:///{path}", "name": "Shop"}

    first = authed_client.post("/api/connect/", body, format="json")
    second = authed_client.post("/api/connect/", body, format="json")

    assert (first.status_code, second.status_code) == (201, 400)
    assert Connection.objects.count() == 1


@pytest.mark.django_db
def test_restoring_samples_does_not_duplicate_encrypted_ones(authed_client, user, key):
    authed_client.post("/api/connections/restore-samples/")
    count = Connection.objects.filter(user=user).count()
    authed_client.post("/api/connections/restore-samples/")

    assert count >= 1
    assert Connection.objects.filter(user=user).count() == count


@pytest.mark.django_db
def test_changing_the_dsn_updates_its_fingerprint(user, key):
    saved = save(user)

    saved.dsn = "postgresql://bob:other@db.example.com:5432/shop"  # pragma: allowlist secret
    saved.save(update_fields=["dsn"])

    saved.refresh_from_db()
    assert saved.dsn_hash == dsn_fingerprint(saved.dsn) != dsn_fingerprint(DSN)


# ── The command ─────────────────────────────────────────────────────


@pytest.mark.django_db
def test_the_command_encrypts_plain_rows_and_is_safe_to_repeat(user, settings, no_key):
    saved = save(user)
    settings.DSN_ENCRYPTION_KEY = new_key()

    assert "Would encrypt: 1" in run("--dry-run")
    assert stored(saved.id) == DSN  # a dry run changes nothing

    assert "Encrypted: 1" in run()
    first = stored(saved.id)
    assert first.startswith(ENCRYPTED_PREFIX)
    assert Connection.objects.get(id=saved.id).dsn == DSN

    again = run()
    assert "Encrypted: 0" in again and "left alone: 1" in again
    assert stored(saved.id) == first


@pytest.mark.django_db
def test_rotating_moves_every_row_to_the_first_key(user, settings, key):
    saved = save(user)
    replacement = new_key()
    settings.DSN_ENCRYPTION_KEY = f"{replacement},{key}"

    assert "Re-encrypted: 1" in run("--rotate")

    # The old key can now be dropped.
    settings.DSN_ENCRYPTION_KEY = replacement
    assert Connection.objects.get(id=saved.id).dsn == DSN


@pytest.mark.django_db
def test_the_command_refuses_to_run_without_a_key(user, no_key):
    save(user)

    with pytest.raises(CommandError, match="DSN_ENCRYPTION_KEY is not set"):
        run()


def test_the_command_can_generate_a_usable_key():
    generated = run("--generate-key").strip()

    Fernet(generated)  # raises if it is not a valid key


# ── Upgrading and deploy check ──────────────────────────────────────


@pytest.mark.django_db
def test_the_upgrade_step_fingerprints_existing_rows(user, no_key):
    from importlib import import_module

    saved = save(user)
    Connection.objects.filter(id=saved.id).update(dsn_hash="")
    migration = import_module("core.migrations.0008_encrypt_connection_dsn")

    migration.fill_fingerprints(None, SimpleEditor)

    saved.refresh_from_db()
    assert saved.dsn_hash == dsn_fingerprint(DSN)


class SimpleEditor:
    connection = django_connection


def test_a_production_deploy_without_the_key_is_flagged(settings):
    settings.DEBUG = False
    settings.DSN_ENCRYPTION_KEY = ""
    assert [w.id for w in dsn_encryption_key_is_set(None)] == ["core.W001"]

    settings.DSN_ENCRYPTION_KEY = new_key()
    assert dsn_encryption_key_is_set(None) == []

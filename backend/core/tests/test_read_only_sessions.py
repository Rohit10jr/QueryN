"""The database itself refuses writes on the connections the agent queries with.

The text check in `sql_toolkit.validate_read_only` is the first defence. These
tests go around it and send write statements straight to the engine, to show
the database session stops them on its own.
"""

from __future__ import annotations

import sqlite3

import pytest
from django.db import connection as django_connection
from sqlalchemy import text
from sqlalchemy.engine import URL
from sqlalchemy.exc import DBAPIError

from core.models import Connection
from core.services.connection import ConnectionService, read_only_engine
from core.services.sql_toolkit import execute_sql_query


@pytest.fixture
def sqlite_connection(user, tmp_path):
    path = tmp_path / "shop.sqlite"
    with sqlite3.connect(path) as db:
        db.execute("CREATE TABLE items (name TEXT)")
        db.execute("INSERT INTO items VALUES ('apple')")
    saved = Connection.objects.create(
        user=user, dsn=f"sqlite:///{path}", database="shop", name="Shop", type="sqlite"
    )
    return saved, path


@pytest.fixture
def postgres_dsn():
    s = django_connection.settings_dict
    return URL.create(
        "postgresql+psycopg",
        username=s["USER"],
        password=s["PASSWORD"],
        host=s["HOST"] or "localhost",
        port=int(s["PORT"] or 5432),
        database=s["NAME"],
    ).render_as_string(hide_password=False)


WRITES = [
    "DELETE FROM items",
    "INSERT INTO items VALUES ('pear')",
    "UPDATE items SET name = 'x'",
    "DROP TABLE items",
    "CREATE TABLE other (id INTEGER)",
]


@pytest.mark.django_db
@pytest.mark.parametrize("statement", WRITES)
def test_sqlite_refuses_a_write_sent_straight_to_the_engine(sqlite_connection, statement):
    saved, path = sqlite_connection
    database = ConnectionService.get_sql_database(saved)

    with pytest.raises(DBAPIError, match="readonly"):
        with database._engine.begin() as connection:
            connection.execute(text(statement))

    with sqlite3.connect(path) as db:
        assert db.execute("SELECT name FROM items").fetchall() == [("apple",)]
        assert db.execute("SELECT count(*) FROM sqlite_master").fetchone() == (1,)


@pytest.mark.django_db
def test_sqlite_still_answers_reads_and_schema_questions(sqlite_connection):
    saved, _path = sqlite_connection
    database = ConnectionService.get_sql_database(saved)

    assert execute_sql_query(database, "SELECT name FROM items")["rows"] == [["apple"]]
    assert database.get_usable_table_names() == ["items"]
    assert "CREATE TABLE items" in database.get_table_info(["items"])


@pytest.mark.django_db
def test_every_new_connection_from_the_pool_is_read_only(sqlite_connection):
    saved, _path = sqlite_connection
    engine = ConnectionService.get_sql_database(saved)._engine

    first, second = engine.connect(), engine.connect()
    try:
        for connection in (first, second):
            assert connection.execute(text("PRAGMA query_only")).scalar() == 1
    finally:
        first.close()
        second.close()


@pytest.mark.django_db
def test_postgresql_refuses_writes_and_allows_reads(postgres_dsn):
    engine = read_only_engine(postgres_dsn)

    with engine.connect() as connection:
        assert connection.execute(text("SELECT 1")).scalar() == 1
        assert connection.execute(text("SHOW transaction_read_only")).scalar() == "on"

    for statement in ("CREATE TABLE read_only_probe (id int)", "DELETE FROM core_customuser"):
        with pytest.raises(DBAPIError, match="read-only transaction"):
            with engine.begin() as connection:
                connection.execute(text(statement))

    # A connection handed back to the pool and taken again is still read-only.
    with engine.connect() as connection:
        assert connection.execute(text("SHOW transaction_read_only")).scalar() == "on"
    engine.dispose()

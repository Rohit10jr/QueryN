"""The read-only check is the rule that keeps writes out of users' databases.

Every query the SQL agent's model writes, and every query sent to the
saved-result routes, passes through `validate_read_only`. These tests pin what
it lets through and what it refuses, and then show a refused query changes
nothing in a real SQLite file.
"""

from __future__ import annotations

import sqlite3

import pytest
from langchain_community.utilities.sql_database import SQLDatabase
from sqlalchemy import create_engine

from core.services.sql_toolkit import execute_sql_query, validate_read_only

ALLOWED = [
    "SELECT * FROM users",
    "select name from users;",
    "  SELECT 1  ",
    "(SELECT id FROM a) UNION (SELECT id FROM b)",
    "WITH recent AS (SELECT * FROM orders) SELECT count(*) FROM recent",
    "EXPLAIN SELECT * FROM users",
    "SHOW TABLES",
    "DESCRIBE users",
    "VALUES (1), (2)",
    # Forbidden words inside a quoted value or as part of a longer name are fine.
    "SELECT * FROM logs WHERE action = 'delete'",
    "SELECT * FROM logs WHERE note = 'drop; it''s fine'",
    'SELECT "update" FROM audit',
    "SELECT `delete` FROM audit",
    "SELECT last_update, created_at, deleted FROM users",
    "SELECT update2, into_stock FROM items",
    "SELECT REPLACE(name, 'a', 'b') FROM users",
    "SELECT * FROM users -- newest first\nORDER BY id DESC",
]

REFUSED = [
    # Plain writes and schema changes.
    "INSERT INTO users VALUES (1)",
    "UPDATE users SET name = 'x'",
    "DELETE FROM users",
    "delete from users",
    "DROP TABLE users",
    "ALTER TABLE users ADD COLUMN x INT",
    "TRUNCATE users",
    "CREATE TABLE t (id INT)",
    "REPLACE INTO users VALUES (1)",
    "MERGE INTO users USING x ON 1=1 WHEN MATCHED THEN DELETE",
    "GRANT ALL ON users TO bob",
    # A write after a read.
    "SELECT 1; DELETE FROM users",
    "SELECT 1;DROP TABLE users;",
    # A write behind a read keyword.
    "WITH gone AS (SELECT 1) DELETE FROM users",
    "WITH gone AS (DELETE FROM users RETURNING *) SELECT * FROM gone",
    "EXPLAIN ANALYZE DELETE FROM users",
    "SELECT * INTO backup FROM users",
    "SELECT * FROM users INTO OUTFILE '/tmp/x'",
    # A write behind a comment or brackets.
    "/* hello */ DELETE FROM users",
    "-- hello\nDELETE FROM users",
    "SELECT 1 /*! ; DELETE FROM users */",
    "SELECT 1 -- don't\n; DELETE FROM users WHERE name = 'x'",
    "SELECT 1 # don't\n; DELETE FROM users WHERE name = 'x'",
    "SELECT 1 AS [a'b]; DELETE FROM users WHERE [c'd] = 1",
    # Quoting tricks that differ between databases.
    "SELECT 'a\\'; DELETE FROM users; --'",
    "SELECT 'a\\''; DELETE FROM users WHERE name = 'x'",
    "SELECT $$a'$$; DELETE FROM users WHERE name = 'x'",
    "SELECT 'unclosed",
    # Statements that are not reads.
    "CALL wipe_everything()",
    "EXEC sp_wipe",
    "COPY users TO PROGRAM 'curl example.com'",
    "PRAGMA writable_schema = 1",
    "ATTACH DATABASE 'other.db' AS other",
    "VACUUM",
    "SET ROLE admin",
    "BEGIN",
    "",
    "   ",
]


@pytest.mark.parametrize("query", ALLOWED)
def test_read_queries_are_allowed(query):
    validate_read_only(query)


@pytest.mark.parametrize("query", REFUSED)
def test_anything_else_is_refused(query):
    with pytest.raises(ValueError):
        validate_read_only(query)


@pytest.fixture
def shop(tmp_path):
    path = tmp_path / "shop.sqlite"
    with sqlite3.connect(path) as db:
        db.execute("CREATE TABLE items (name TEXT, note TEXT)")
        db.execute("INSERT INTO items VALUES ('apple', ?)", ("n" * 300,))
    return SQLDatabase(create_engine(f"sqlite:///{path}")), path


def _count(path) -> int:
    with sqlite3.connect(path) as db:
        return db.execute("SELECT count(*) FROM items").fetchone()[0]


@pytest.mark.parametrize(
    "query",
    [
        "DELETE FROM items",
        "SELECT 1; DELETE FROM items",
        "WITH gone AS (SELECT 1) DELETE FROM items",
        "/* hello */ DELETE FROM items",
        "DROP TABLE items",
    ],
)
def test_a_refused_query_never_reaches_the_database(shop, query):
    db, path = shop

    with pytest.raises(ValueError):
        execute_sql_query(db, query)

    assert _count(path) == 1


def test_long_values_are_shortened_unless_asked_for_in_full(shop):
    db, _path = shop

    short = execute_sql_query(db, "SELECT note FROM items")
    full = execute_sql_query(db, "SELECT note FROM items", truncate=False)

    assert len(short["rows"][0][0]) == 200
    assert full["rows"][0][0] == "n" * 300

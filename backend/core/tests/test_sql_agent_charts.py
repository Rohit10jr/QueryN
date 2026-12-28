"""The SQL agent's chart tool draws the rows of the query that came before it.

The tools are called directly, the way the graph's tool node calls them, with
a small SQLite file as the database. No model is involved.
"""

from __future__ import annotations

import json
import sqlite3
from types import SimpleNamespace

import pytest
from langchain_community.utilities.sql_database import SQLDatabase
from sqlalchemy import create_engine

from core.sql_agent import UserContext, generate_chart, run_sql_query

TWO_COLUMNS = "SELECT name, qty FROM items ORDER BY name"


@pytest.fixture
def runtime(tmp_path):
    path = tmp_path / "shop.sqlite"
    with sqlite3.connect(path) as db:
        db.execute("CREATE TABLE items (name TEXT, qty INTEGER, price REAL)")
        db.executemany("INSERT INTO items VALUES (?, ?, 1.5)", [("apple", 3), ("pear", 5)])
    database = SQLDatabase(create_engine(f"sqlite:///{path}"))
    return SimpleNamespace(context=UserContext(user_id="1", db=database, connection=None))


def query(runtime, sql, **flags):
    """What the model reads back from the query tool."""
    return run_sql_query.func(query=sql, runtime=runtime, **flags)[0]


def chart_drawn_with(runtime, sql, **flags) -> str | None:
    """The chart the query tool draws together with a query marked for one."""
    drawn = run_sql_query.func(query=sql, runtime=runtime, **flags)[1]
    return f"CHART_JSON:{drawn['chart']['chartjs_json']}" if drawn else None


def chart(runtime, chart_type="bar"):
    return generate_chart.func(chart_type=chart_type, title="Stock", runtime=runtime)


def data_of(result: str) -> tuple[list, list]:
    assert result.startswith("CHART_JSON:"), result
    config = json.loads(result.removeprefix("CHART_JSON:"))
    return config["data"]["labels"], config["data"]["datasets"][0]["data"]


@pytest.mark.parametrize(
    "flags",
    [
        {"for_chart": True, "chart_type": "bar"},
        # What models often send: one of the two flags, or neither.
        {"for_chart": True},
        {"chart_type": "bar"},
        {},
    ],
)
def test_the_chart_holds_the_rows_of_the_last_query(runtime, flags):
    # Marked for a chart, the query brings its chart with it; otherwise the
    # chart tool draws it. Either way it holds the rows.
    drawn = chart_drawn_with(runtime, TWO_COLUMNS, **flags) or chart(runtime)

    assert data_of(drawn) == (["apple", "pear"], [3, 5])


def test_a_scatter_chart_gets_points(runtime):
    query(runtime, "SELECT qty, price FROM items ORDER BY qty", for_chart=True)

    result = chart(runtime, "scatter")

    config = json.loads(result.removeprefix("CHART_JSON:"))
    assert config["data"]["datasets"][0]["data"] == [{"x": 3, "y": 1.5}, {"x": 5, "y": 1.5}]


def test_the_chart_follows_the_most_recent_query(runtime):
    query(runtime, TWO_COLUMNS, for_chart=True, chart_type="bar")
    query(runtime, "SELECT name, qty FROM items WHERE qty > 4")

    assert data_of(chart(runtime)) == (["pear"], [5])


def test_no_chart_without_a_query_first(runtime):
    result = chart(runtime)

    assert result.startswith("ERROR")
    assert "run_sql_query" in result


def test_no_chart_from_a_query_with_the_wrong_number_of_columns(runtime):
    query(runtime, "SELECT name, qty, price FROM items")

    result = chart(runtime)

    assert result.startswith("ERROR")
    assert "exactly 2 columns" in result


def test_no_chart_from_a_query_with_no_rows(runtime):
    query(runtime, "SELECT name, qty FROM items WHERE qty > 100")

    assert chart(runtime).startswith("ERROR")


def test_a_failed_query_does_not_replace_the_rows_kept_for_the_chart(runtime):
    query(runtime, TWO_COLUMNS)
    failed = query(runtime, "DELETE FROM items")

    assert failed.startswith("ERROR")
    assert data_of(chart(runtime)) == (["apple", "pear"], [3, 5])


def test_an_unknown_chart_type_is_refused(runtime):
    query(runtime, TWO_COLUMNS)

    assert chart(runtime, "radar").startswith("ERROR")


@pytest.mark.parametrize(
    ("named", "kind"), [("pie", "doughnut"), ("Donut", "doughnut"), ("column", "bar")]
)
def test_the_names_models_use_for_chart_types_are_understood(runtime, named, kind):
    query(runtime, TWO_COLUMNS)

    assert json.loads(chart(runtime, named).removeprefix("CHART_JSON:"))["type"] == kind


def test_a_chart_type_the_query_tool_does_not_know_does_not_fail_the_query(runtime):
    """It used to answer with an error, and the model tried the query again and again."""
    reply = query(runtime, TWO_COLUMNS, for_chart=True, chart_type="donut")

    assert not reply.startswith("ERROR") and "doughnut chart of this result is now shown" in reply

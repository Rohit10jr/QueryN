"""Helpers the saved-result views use to run SQL and fill charts.

execute_sql_query(db, query) - Run a read-only query; returns columns and rows.
validate_read_only(query) - Reject anything that is not a read.
fill_chart_with_data(chart_json, columns, rows, chart_type) - Put data into a chart config.
truncate_value(content, length) - Shorten long string values.
"""

import json
import logging
import re
from enum import StrEnum
from typing import Any, Optional

from langchain_community.utilities.sql_database import SQLDatabase
from sqlalchemy import text

logger = logging.getLogger(__name__)


class ChartType(StrEnum):
    bar = "bar"
    doughnut = "doughnut"
    line = "line"
    scatter = "scatter"


def truncate_value(content: Any, length: int = 200) -> Any:
    """Truncate a string value to a max length."""
    if not isinstance(content, str) or length <= 0:
        return content
    if len(content) <= length:
        return content
    return content[: length - 3] + "..."


# ── Read-only check ─────────────────────────────────────────────────
#
# Every query the agent or a user runs against a connected database passes
# through validate_read_only first. The databases belong to users, and the SQL
# is written by a model or typed into a request, so nothing that can change
# data may get through. The check is deliberately strict: when it cannot be
# sure, it refuses, and the caller sees an error it can correct.
#
# It is a text check, not a SQL parser. It cannot see what a database function
# does once called, so a read-only database user remains the stronger defence.

# The only words a query may start with.
READ_STARTS = frozenset({"SELECT", "WITH", "SHOW", "DESCRIBE", "DESC", "EXPLAIN", "VALUES"})

# Words that may not appear anywhere outside a quoted value. This is what stops
# a write hidden behind a read, such as `WITH x AS (...) DELETE ...`,
# `EXPLAIN ANALYZE UPDATE ...` or `SELECT ... INTO new_table`.
FORBIDDEN_KEYWORDS = frozenset(
    {
        "INSERT",
        "UPDATE",
        "DELETE",
        "DROP",
        "ALTER",
        "TRUNCATE",
        "CREATE",
        "MERGE",
        "GRANT",
        "REVOKE",
        "INTO",
        "CALL",
        "EXEC",
        "EXECUTE",
        "COPY",
        "ATTACH",
        "DETACH",
        "VACUUM",
        "PRAGMA",
    }
)

# Comments, backslashes, dollar signs and square brackets change where a quoted
# value ends, and the rules differ between databases. A query containing any of
# them is checked as raw text, with nothing treated as a quoted value.
_AMBIGUOUS_QUOTING = re.compile(r"--|/\*|#|\\|\$|\[")
# 'text', "name" and `name`, with a doubled quote as the escape.
_QUOTED = re.compile(r"'(?:[^']|'')*'|\"(?:[^\"]|\"\")*\"|`(?:[^`]|``)*`")
_WORD = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")


def validate_read_only(query: str) -> None:
    """Raise ValueError unless the query is a single read-only statement."""
    if not query or not query.strip():
        raise ValueError("The query is empty.")

    if _AMBIGUOUS_QUOTING.search(query):
        code = query
    else:
        code = _QUOTED.sub("''", query)
        if "'" in code.replace("''", "") or '"' in code or "`" in code:
            raise ValueError("The query has an unclosed quote.")

    # One statement only: a semicolon may only end the query.
    if ";" in code.strip().rstrip(";"):
        raise ValueError(
            "Only one statement is allowed per query. Remove the semicolon and anything after it."
        )

    words = [w.upper() for w in _WORD.findall(code)]
    if not words or words[0] not in READ_STARTS:
        raise ValueError(
            f"{words[0] if words else 'This'} statements are not allowed. "
            "Only read-only queries (SELECT, WITH, SHOW, DESCRIBE, EXPLAIN) are permitted."
        )

    forbidden = sorted(FORBIDDEN_KEYWORDS.intersection(words))
    if forbidden:
        raise ValueError(
            f"{forbidden[0]} is not allowed. Only read-only queries are permitted. "
            "If this is a column or table name, wrap it in double quotes; "
            "if it is in a comment, remove the comment."
        )


def execute_sql_query(
    db: SQLDatabase,
    query: str,
    for_chart: bool = False,
    chart_type: Optional[ChartType] = None,
    truncate: bool = True,
) -> dict:
    """Execute SQL and return {"columns": [...], "rows": [...]}.

    Long text values are shortened by default, which keeps the model's input
    small. Pass truncate=False where the caller needs the full values.
    """
    validate_read_only(query)

    with db._engine.connect() as conn:
        result = conn.execute(text(query))
        columns = list(result.keys())
        rows = [list(row) for row in result.fetchall()]

    truncated_rows = [[truncate_value(cell) if truncate else cell for cell in row] for row in rows]

    if for_chart and chart_type in (
        ChartType.bar,
        ChartType.line,
        ChartType.doughnut,
        ChartType.scatter,
    ):
        if not truncated_rows:
            raise ValueError("No data returned from the query.")
        if len(truncated_rows[0]) != 2:
            raise ValueError(
                f"Chart requires exactly 2 columns (labels, values), but got {len(truncated_rows[0])}. "
                f"Columns: {columns}. Please rewrite the SQL to SELECT only 2 columns."
            )

    return {"columns": columns, "rows": truncated_rows}


# ── Chart Config Builder ────────────────────────────────────────────


def build_chart_config(chart_type: ChartType, title: str) -> dict:
    """Build a Chart.js config template. Data will be filled in by the frontend or result service."""
    base = {
        "type": chart_type.value,
        "data": {
            "labels": [],
            "datasets": [
                {
                    "data": [],
                }
            ],
        },
        "options": {
            "plugins": {
                "legend": {"display": chart_type == ChartType.doughnut},
                "title": {"display": True, "text": title},
            },
        },
    }

    if chart_type == ChartType.bar:
        base["data"]["datasets"][0]["backgroundColor"] = [
            "rgba(255, 99, 132, 0.5)",
            "rgba(255, 159, 64, 0.5)",
            "rgba(255, 205, 86, 0.5)",
            "rgba(75, 192, 192, 0.5)",
            "rgba(54, 162, 235, 0.5)",
            "rgba(153, 102, 255, 0.5)",
            "rgba(201, 203, 207, 0.5)",
        ]
    elif chart_type == ChartType.line:
        base["data"]["datasets"][0]["fill"] = False
        base["data"]["datasets"][0]["tension"] = 0.1
    elif chart_type == ChartType.doughnut:
        base["data"]["datasets"][0]["backgroundColor"] = [
            "rgb(255, 99, 132)",
            "rgb(54, 162, 235)",
            "rgb(255, 205, 86)",
            "rgb(75, 192, 192)",
            "rgb(153, 102, 255)",
        ]
        base["data"]["datasets"][0]["hoverOffset"] = 4
    elif chart_type == ChartType.scatter:
        base["options"]["scales"] = {
            "x": {"type": "linear", "position": "bottom"},
            "y": {"type": "linear", "position": "left"},
        }

    return base


def fill_chart_with_data(chart_json: str, columns: list, rows: list, chart_type: str) -> str:
    """Insert query result data into a Chart.js JSON config."""
    config = json.loads(chart_json)
    ct = ChartType[chart_type]

    if ct in (ChartType.bar, ChartType.line, ChartType.doughnut):
        config["data"]["labels"] = [row[0] for row in rows]
        config["data"]["datasets"][0]["data"] = [row[1] for row in rows]
    elif ct == ChartType.scatter:
        config["data"]["datasets"][0]["data"] = [{"x": row[0], "y": row[1]} for row in rows]

    return json.dumps(config)


def chart_of(message) -> dict | None:
    """The chart drawn with a run_sql_query result: {"chartjs_json", "chart_type", "title"}."""
    artifact = getattr(message, "artifact", None)
    if artifact is None and isinstance(message, dict):
        artifact = message.get("artifact")
    chart = artifact.get("chart") if isinstance(artifact, dict) else None
    return chart if isinstance(chart, dict) and chart.get("chartjs_json") else None

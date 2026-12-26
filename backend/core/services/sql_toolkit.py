"""Helpers the saved-result views use to run SQL and fill charts.

execute_sql_query(db, query) - Run a read-only query; returns columns and rows.
validate_read_only(query) - Reject anything that is not a read.
fill_chart_with_data(chart_json, columns, rows, chart_type) - Put data into a chart config.
truncate_value(content, length) - Shorten long string values.
"""

import json
import logging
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


FORBIDDEN_KEYWORDS = {
    "INSERT",
    "UPDATE",
    "DELETE",
    "DROP",
    "ALTER",
    "TRUNCATE",
    "CREATE",
    "REPLACE",
    "MERGE",
    "GRANT",
    "REVOKE",
}


def validate_read_only(query: str) -> None:
    """Raise ValueError if the query is not a read-only SELECT statement."""
    first_keyword = query.strip().split()[0].upper() if query.strip() else ""
    if first_keyword in FORBIDDEN_KEYWORDS:
        raise ValueError(
            f"{first_keyword} statements are not allowed. Only SELECT queries are permitted."
        )


def execute_sql_query(
    db: SQLDatabase, query: str, for_chart: bool = False, chart_type: Optional[ChartType] = None
) -> dict:
    """Execute SQL and return {"columns": [...], "rows": [...]}."""
    validate_read_only(query)

    with db._engine.connect() as conn:
        result = conn.execute(text(query))
        columns = list(result.keys())
        rows = [list(row) for row in result.fetchall()]

    # Truncate long string values
    truncated_rows = []
    for row in rows:
        truncated_rows.append([truncate_value(cell) for cell in row])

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


def _build_chart_config(chart_type: ChartType, title: str) -> dict:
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

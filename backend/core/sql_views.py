"""Saved-result features of a SQL chat: list, run SQL, edit, refresh chart, CSV.

Status: backend only. No client screen calls these five routes yet. The
client receives the result ids they need but does not use them. They are kept
for a results panel (editable SQL, refreshable charts, CSV download).

Where the data comes from:
    While the SQL agent (`sql_agent.py`) answers, it stores a `Result` row for
    each query it writes (SQL_QUERY_STRING), each successful run
    (SQL_QUERY_RUN_RESULT) and each chart (CHART_GENERATION_RESULT), and sends
    each row's id to the client in a `result` event of the stream.

Routes:
    GET   /api/conversation/<thread_id>/results/   ThreadResultsView
    POST  /api/conversation/<thread_id>/run-sql/   RunSQLView
    PATCH /api/result/sql/<result_id>/             SQLResultUpdateView
    PATCH /api/result/chart/<result_id>/refresh/   ChartRefreshView
    GET   /api/result/<result_id>/export-csv/      ExportCSVView

Rules that hold for all of them:
    - The caller must be signed in and own the chat. A `Result` row has a
      thread id and no user, so ownership is resolved through the chat with
      that thread id (`_owned_result`).
    - SQL always runs through `execute_sql_query`, which allows reads only.
    - Queries run against the database connection linked to the chat.

How results are linked:
    A chart points at the run result it was drawn from (`linked_id`), and
    that run result points at the query that produced it. Refreshing a chart
    follows chart -> run result -> query and re-runs the query.
"""

import csv
import json
import logging
from io import StringIO

from django.http import StreamingHttpResponse
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from core.models import ChatSession, Result
from core.serializers import ResultOutSerializer
from core.services.connection import ConnectionError, ConnectionService
from core.services.sql_toolkit import ChartType, execute_sql_query, fill_chart_with_data

logger = logging.getLogger(__name__)


def _owned_result(user, result_id, result_type):
    """Return (result, chat) for a saved result of this type in one of the user's chats.

    A `Result` row carries only a thread id, so the owner is the user of the
    chat with that thread id. Without this check any signed-in user holding a
    result id could re-run its query against the owner's database. Returns
    (None, None) both when the result is missing and when it belongs to
    someone else, so the two cases cannot be told apart from outside.
    """
    result = Result.objects.filter(id=result_id, type=result_type).first()
    if result is None:
        return None, None
    chat = ChatSession.objects.filter(thread_id=result.thread_id, user=user).first()
    if chat is None:
        return None, None
    return result, chat


def _query_behind_chart(chart):
    """The saved query a chart was drawn from, or None.

    The agent links a chart to the run result it used, and the run result to
    the query that produced it. Everything stays inside the chart's own chat.
    """
    run = Result.objects.filter(
        id=chart.linked_id,
        type=Result.ResultType.SQL_QUERY_RUN_RESULT,
        thread_id=chart.thread_id,
    ).first()
    if run is None:
        return None
    queries = Result.objects.filter(
        type=Result.ResultType.SQL_QUERY_STRING, thread_id=chart.thread_id
    )
    if run.linked_id:
        return queries.filter(id=run.linked_id).first()
    # Run results saved before they were linked to their query: the agent
    # writes the query just before running it, so take the latest one.
    return queries.filter(created_at__lte=run.created_at).order_by("-created_at").first()


def _redraw_chart(chart, query, chat) -> str:
    """Re-run the chart's query, save the chart with the new rows and return its config."""
    chart_content = json.loads(chart.content)
    chart_type = chart_content.get("chart_type")
    if not chart_type:
        # Charts saved before the type was stored: read it from the config.
        chart_type = json.loads(chart_content["chartjs_json"]).get("type", "bar")

    db = ConnectionService.get_sql_database(chat.connection)
    data = execute_sql_query(
        db, json.loads(query.content)["sql"], for_chart=True, chart_type=ChartType[chart_type]
    )
    chart_content["chartjs_json"] = fill_chart_with_data(
        chart_content["chartjs_json"], data["columns"], data["rows"], chart_type
    )
    chart.content = json.dumps(chart_content)
    chart.save()
    return chart_content["chartjs_json"]


class ThreadResultsView(APIView):
    """List everything the agent saved in one chat.

    GET /api/conversation/<thread_id>/results/

    Returns the chat's `Result` rows (queries, run results, charts), oldest
    first, as `{"data": [...]}`. 404 if the chat is not the caller's.
    Not called by the client yet.
    """

    permission_classes = [IsAuthenticated]

    def get(self, request, thread_id):
        try:
            chat = ChatSession.objects.get(thread_id=thread_id, user=request.user)
        except ChatSession.DoesNotExist:
            return Response({"error": "Conversation not found"}, status=status.HTTP_404_NOT_FOUND)

        results = Result.objects.filter(thread_id=thread_id).order_by("created_at")
        return Response(
            {
                "data": ResultOutSerializer(results, many=True).data,
            }
        )


class RunSQLView(APIView):
    """Run SQL typed by the user against the chat's database.

    POST /api/conversation/<thread_id>/run-sql/
    Body: `sql` (required), `linked_id` (optional, echoed back so a client can
    match the answer to the result it belongs to).

    Returns `{"data": {"columns", "rows", "linked_id"}}`. Nothing is saved.
    Only reads are allowed; a write statement, a failed query or a chat
    without a connection gives 400. 404 if the chat is not the caller's.
    Not called by the client yet.
    """

    permission_classes = [IsAuthenticated]

    def post(self, request, thread_id):
        sql = request.data.get("sql")
        linked_id = request.data.get("linked_id")

        if not sql:
            return Response({"error": "sql is required"}, status=status.HTTP_400_BAD_REQUEST)

        try:
            chat = ChatSession.objects.get(thread_id=thread_id, user=request.user)
        except ChatSession.DoesNotExist:
            return Response({"error": "Conversation not found"}, status=status.HTTP_404_NOT_FOUND)

        if not chat.connection:
            return Response(
                {"error": "This conversation has no database connection"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            db = ConnectionService.get_sql_database(chat.connection)
            result = execute_sql_query(db, sql)
            return Response(
                {
                    "data": {
                        "columns": result["columns"],
                        "rows": result["rows"],
                        "linked_id": linked_id,
                    }
                }
            )
        except ConnectionError as e:
            return Response({"error": str(e)}, status=status.HTTP_400_BAD_REQUEST)
        except Exception as e:
            return Response(
                {"error": f"SQL execution failed: {e}"}, status=status.HTTP_400_BAD_REQUEST
            )


class SQLResultUpdateView(APIView):
    """Replace the SQL of a saved query.

    PATCH /api/result/sql/<result_id>/
    Body: `sql` (required), `for_chart` (optional; also refresh the chart
    drawn from this query).

    Stores the new SQL on the SQL_QUERY_STRING row and returns the row. The
    SQL is not run here unless `for_chart` is set. 404 if the result is not
    in one of the caller's chats.
    If the chart cannot be redrawn (for example the new SQL does not return
    two columns), the SQL is still saved and the answer has no `chart` key.
    Not called by the client yet.
    """

    permission_classes = [IsAuthenticated]

    def patch(self, request, result_id):
        sql = request.data.get("sql")
        for_chart = request.data.get("for_chart", False)

        if not sql:
            return Response({"error": "sql is required"}, status=status.HTTP_400_BAD_REQUEST)

        result, chat = _owned_result(request.user, result_id, Result.ResultType.SQL_QUERY_STRING)
        if result is None:
            return Response({"error": "SQL result not found"}, status=status.HTTP_404_NOT_FOUND)

        # Update the stored SQL
        content = json.loads(result.content)
        content["sql"] = sql
        result.content = json.dumps(content)
        result.save()

        response_data = {"data": ResultOutSerializer(result).data}

        # If linked to a chart, refresh the chart too
        if for_chart:
            chart_data = self._refresh_linked_chart(result, chat)
            if chart_data:
                response_data["chart"] = chart_data

        return Response(response_data)

    def _refresh_linked_chart(self, sql_result, chat):
        """Redraw the chart drawn from this query, if there is one."""
        if not chat.connection:
            return None
        charts = Result.objects.filter(
            type=Result.ResultType.CHART_GENERATION_RESULT, thread_id=sql_result.thread_id
        ).order_by("-created_at")
        chart = next((c for c in charts if _query_behind_chart(c) == sql_result), None)
        if chart is None:
            return None
        try:
            return {
                "chartjs_json": _redraw_chart(chart, sql_result, chat),
                "result_id": str(chart.id),
            }
        except Exception:
            # The new SQL is saved either way; the chart keeps its old data.
            logger.exception("Chart refresh failed for result %s", chart.id)
            return None


class ChartRefreshView(APIView):
    """Redraw a saved chart with the database's current data.

    PATCH /api/result/chart/<result_id>/refresh/

    Re-runs the query behind the chart, fills the chart config with the new
    rows, saves it and returns `{"data": {"chartjs_json", "created_at"}}`.
    404 if the chart is not in one of the caller's chats.
    400 if the query fails or no longer returns two columns.
    Not called by the client yet.
    """

    permission_classes = [IsAuthenticated]

    def patch(self, request, result_id):
        chart_result, chat = _owned_result(
            request.user, result_id, Result.ResultType.CHART_GENERATION_RESULT
        )
        if chart_result is None:
            return Response({"error": "Chart result not found"}, status=status.HTTP_404_NOT_FOUND)

        query = _query_behind_chart(chart_result)
        if query is None:
            return Response(
                {"error": "Linked SQL result not found"}, status=status.HTTP_404_NOT_FOUND
            )

        if not chat.connection:
            return Response(
                {"error": "No database connection found"}, status=status.HTTP_400_BAD_REQUEST
            )

        try:
            updated_json = _redraw_chart(chart_result, query, chat)
        except Exception as e:
            return Response(
                {"error": f"Chart refresh failed: {e}"}, status=status.HTTP_400_BAD_REQUEST
            )

        return Response(
            {
                "data": {
                    "chartjs_json": updated_json,
                    "created_at": chart_result.created_at.isoformat(),
                }
            }
        )


class ExportCSVView(APIView):
    """Download the current result of a saved query as a CSV file.

    GET /api/result/<result_id>/export-csv/

    Re-runs the saved SQL (it does not replay the rows the agent saw) and
    streams a header row and the data rows as `export_<id>.csv`, with values
    in full.
    404 if the result is not in one of the caller's chats; 400 if the chat
    has no connection or the query fails. Not called by the client yet.
    """

    permission_classes = [IsAuthenticated]

    def get(self, request, result_id):
        result, chat = _owned_result(request.user, result_id, Result.ResultType.SQL_QUERY_STRING)
        if result is None:
            return Response({"error": "SQL result not found"}, status=status.HTTP_404_NOT_FOUND)

        content = json.loads(result.content)
        sql = content["sql"]

        if not chat.connection:
            return Response(
                {"error": "No database connection found"}, status=status.HTTP_400_BAD_REQUEST
            )

        try:
            db = ConnectionService.get_sql_database(chat.connection)
            query_data = execute_sql_query(db, sql, truncate=False)

            def csv_generator():
                buffer = StringIO()
                writer = csv.writer(buffer)

                # Header row
                writer.writerow(query_data["columns"])
                yield buffer.getvalue()
                buffer.seek(0)
                buffer.truncate(0)

                # Data rows
                for row in query_data["rows"]:
                    writer.writerow(row)
                    if buffer.tell() > 1024 * 1024:  # Flush every ~1MB
                        yield buffer.getvalue()
                        buffer.seek(0)
                        buffer.truncate(0)

                yield buffer.getvalue()

            response = StreamingHttpResponse(csv_generator(), content_type="text/csv")
            response["Content-Disposition"] = (
                f"attachment; filename=export_{str(result_id)[:8]}.csv"
            )
            return response

        except Exception as e:
            return Response(
                {"error": f"CSV export failed: {e}"}, status=status.HTTP_400_BAD_REQUEST
            )

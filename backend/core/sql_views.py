"""Views that work on the results the SQL agent saves during a chat.

Each time the agent writes a query, runs it or draws a chart it stores a
`Result` row and sends its id to the client. These views list those rows, run
SQL typed by the user, edit a saved query, refresh a chart and export a query
as CSV. All SQL goes through `execute_sql_query`, which allows reads only.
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


class ThreadResultsView(APIView):
    """GET /api/conversation/<thread_id>/results/ —  Returns all saved Result records for a given conversation thread in chronological order."""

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
    """POST /api/conversation/<thread_id>/run-sql/ — Executes a raw read-only SQL query directly against the database linked to a conversation and returns columns and rows."""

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
    """PATCH /api/result/sql/<id>/ — Updates a saved SQL query string result and can optionally rerun it to refresh a linked chart."""

    permission_classes = [IsAuthenticated]

    def patch(self, request, result_id):
        sql = request.data.get("sql")
        for_chart = request.data.get("for_chart", False)

        if not sql:
            return Response({"error": "sql is required"}, status=status.HTTP_400_BAD_REQUEST)

        result, _chat = _owned_result(request.user, result_id, Result.ResultType.SQL_QUERY_STRING)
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
            chart_data = self._refresh_linked_chart(result)
            if chart_data:
                response_data["chart"] = chart_data

        return Response(response_data)

    def _refresh_linked_chart(self, sql_result):
        """Find and refresh the chart linked to this SQL result."""
        # Find the run result linked to this SQL
        run_result = Result.objects.filter(
            type=Result.ResultType.SQL_QUERY_RUN_RESULT,
            linked_id=sql_result.id,
        ).first()

        if not run_result:
            return None

        # Find the chart linked to the run result
        chart_result = Result.objects.filter(
            type=Result.ResultType.CHART_GENERATION_RESULT,
            linked_id=run_result.id,
        ).first()

        if not chart_result:
            return None

        # Re-run the SQL and update the chart
        try:
            chat = ChatSession.objects.filter(thread_id=sql_result.thread_id).first()
            if not chat or not chat.connection:
                return None

            db = ConnectionService.get_sql_database(chat.connection)
            content = json.loads(sql_result.content)
            chart_content = json.loads(chart_result.content)

            query_data = execute_sql_query(
                db,
                content["sql"],
                for_chart=True,
                chart_type=ChartType[chart_content.get("chart_type", "bar")],
            )
            updated_json = fill_chart_with_data(
                chart_content["chartjs_json"],
                query_data["columns"],
                query_data["rows"],
                chart_content.get("chart_type", "bar"),
            )

            chart_content["chartjs_json"] = updated_json
            chart_result.content = json.dumps(chart_content)
            chart_result.save()

            return {"chartjs_json": updated_json, "result_id": str(chart_result.id)}
        except Exception as e:
            logger.error(f"Chart refresh failed: {e}")
            return None


class ChartRefreshView(APIView):
    """PATCH /api/result/chart/<id>/refresh/ — Re-runs the SQL behind a saved chart result and updates the chart JSON with fresh database data."""

    permission_classes = [IsAuthenticated]

    def patch(self, request, result_id):
        chart_result, chat = _owned_result(
            request.user, result_id, Result.ResultType.CHART_GENERATION_RESULT
        )
        if chart_result is None:
            return Response({"error": "Chart result not found"}, status=status.HTTP_404_NOT_FOUND)

        chart_content = json.loads(chart_result.content)

        if not chart_result.linked_id:
            return Response(
                {"error": "Chart has no linked SQL result"}, status=status.HTTP_400_BAD_REQUEST
            )

        # Follow the chain: chart → run result → SQL string
        try:
            sql_result = Result.objects.get(
                id=chart_result.linked_id, type=Result.ResultType.SQL_QUERY_STRING
            )
        except Result.DoesNotExist:
            return Response(
                {"error": "Linked SQL result not found"}, status=status.HTTP_404_NOT_FOUND
            )

        sql_content = json.loads(sql_result.content)

        if not chat.connection:
            return Response(
                {"error": "No database connection found"}, status=status.HTTP_400_BAD_REQUEST
            )

        try:
            db = ConnectionService.get_sql_database(chat.connection)
            chart_type = chart_content.get("chart_type", "bar")
            query_data = execute_sql_query(
                db, sql_content["sql"], for_chart=True, chart_type=ChartType[chart_type]
            )
            updated_json = fill_chart_with_data(
                chart_content["chartjs_json"],
                query_data["columns"],
                query_data["rows"],
                chart_type,
            )

            chart_content["chartjs_json"] = updated_json
            chart_result.content = json.dumps(chart_content)
            chart_result.save()

            return Response(
                {
                    "data": {
                        "chartjs_json": updated_json,
                        "created_at": chart_result.created_at.isoformat(),
                    }
                }
            )
        except Exception as e:
            return Response(
                {"error": f"Chart refresh failed: {e}"}, status=status.HTTP_400_BAD_REQUEST
            )


class ExportCSVView(APIView):
    """GET /api/result/<id>/export-csv/ — Re-executes a saved SQL query and streams the current result as a downloadable CSV file."""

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
            query_data = execute_sql_query(db, sql)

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

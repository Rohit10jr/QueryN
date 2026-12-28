"""Streaming HTTP endpoint for the AGENTIC schema agent.

One of two schema agent designs, served at `/api/schema-agent/agentic/`. The
client uses the other one, `core/schema_agent_hybrid.py`, at
`/api/schema-agent/`. Both speak the same protocol, so a client can call either
without changes.

Design (graph in `core/services/schema_graph.py`):

    START -> summarize -> recall -> agent <-> tools -> END

A single model is in charge. It decides when to call the four tools
(`generate_schema`, `validate_schema_json`, `generate_sql`, `validate_sql`) and
loops until it is done. The schema and SQL travel through the conversation as
tool results.

Trade-off against the hybrid design: more flexible (the model can validate,
revise and retry as it sees fit), but each loop resends the growing history, so
a request costs more tokens and its length is not bounded. Prefer the hybrid
when per-minute token limits are tight.

What this module does around the graph:

1. Checks the request, the model choice and that the project is the caller's.
2. Registers the run, so a second request on the same project is refused with
   409 while one is in flight, and so the run can be cancelled.
3. Streams the graph and translates its events into server-sent events.
4. Saves the generated schema and SQL onto the `SchemaProject`.
5. On a new project's first answer, generates its title.
6. Indexes the conversation for search and extracts long-term memories.
7. Deletes a new project that never produced an answer, unless it was cancelled.

Server-sent events, in the order a client sees them:

    thread_created  new project only; carries its slug
    run_started     carries the run_id to pass to POST /api/runs/<id>/cancel/
    node_start      the agent called a tool; carries a progress label
    token           a piece of the agent's reply
    result          a finished artifact: result_type SCHEMA or SQL
    done            the complete reply text
    title           new project only; the generated title
    cancelled       the run was stopped; nothing follows
    error           classified failure: code, message, retryable,
                    retry_after_seconds, run_id (see `core/errors.py`)

Other code imports `schema_agent` and `pg_checkpointer` from here to read and
delete schema conversations (`core/chat_views.py`, `core/schema_views.py`, the
`reindex_search` command). That works for either design because both store
conversations in the same checkpoint tables, keyed by project slug.
"""

import json
import logging
from uuid import uuid4

from django.http import HttpResponse, StreamingHttpResponse
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from core.errors import classify_error
from core.models import ConversationMessage, SchemaProject
from core.services import llm, run_registry
from core.services import memory as ltm
from core.services.schema_graph import (
    SchemaContext,
    pg_checkpointer,
    schema_agent,
)
from core.services.schema_project import persist_schema_project
from core.utils import generate_chat_title

logger = logging.getLogger(__name__)


def _sse(payload: dict) -> str:
    return f"data: {json.dumps(payload, default=str)}\n\n"


# Progress labels surfaced to the UI when the agent invokes a tool.
_TOOL_LABELS = {
    "generate_schema": "Designing the schema",
    "generate_sql": "Writing SQL + seed data",
    "validate_schema_json": "Validating the schema",
    "validate_sql": "Validating SQL",
}


def _parse_artifact(content) -> dict | None:
    """Parse a tool message's JSON content into an artifact dict, or None."""
    try:
        payload = json.loads(str(content or ""))
    except Exception:
        return None
    return payload if isinstance(payload, dict) else None


class SchemaAgent(APIView):
    """Streaming endpoint for the agentic schema agent. See the module docstring."""

    permission_classes = [IsAuthenticated]

    def get(self, request):
        return HttpResponse("Schema agent is running.")

    def post(self, request):
        query = request.data.get("query")
        thread_id = str(request.data.get("thread_id") or uuid4().hex)

        if not query:
            return Response({"error": "query is required"}, status=status.HTTP_400_BAD_REQUEST)

        try:
            model = llm.resolve_chat_ref(request.data.get("model"))
        except llm.ModelsNotConfigured as e:
            return Response({"error": str(e)}, status=status.HTTP_503_SERVICE_UNAVAILABLE)

        # Reject a second POST on the same thread while a run is in flight.
        # The client reads the existing run_id and can cancel it before retrying.
        run_id = uuid4().hex
        try:
            handle = run_registry.register(
                run_id=run_id,
                user_id=str(request.user.id),
                agent="schema",
                thread_id=thread_id,
            )
        except run_registry.ConcurrentRunError as e:
            return Response(
                {
                    "error": "A run is already in flight on this thread",
                    "run_id": e.existing.run_id,
                },
                status=status.HTTP_409_CONFLICT,
            )

        # Get or create the project up-front so the checkpointer has a stable
        # slug. Empty projects (failed first turn) are cleaned up in finally.
        # Every exit before the stream starts must release the registration,
        # or the thread would refuse all later requests.
        try:
            project, new_project = SchemaProject.objects.get_or_create(
                slug=thread_id,
                defaults={"user": request.user},
            )
            if not new_project and project.user != request.user:
                run_registry.unregister(run_id)
                return Response(
                    {"error": "Unauthorized project access"},
                    status=status.HTTP_403_FORBIDDEN,
                )
        except Exception:
            run_registry.unregister(run_id)
            raise

        config = {"configurable": {"thread_id": thread_id}}
        context = SchemaContext(user_id=str(request.user.id), model=model)

        def stream_generator():
            produced_response = False
            was_cancelled = False
            final_text = ""
            latest_schema: dict | None = None  # last generate_schema `schema` dict
            latest_sql: dict | None = None  # last generate_sql artifact

            try:
                if new_project:
                    yield _sse({"type": "thread_created", "slug": thread_id})

                # Tell the client the run_id so it can target POST /runs/<id>/cancel/.
                yield _sse({"type": "run_started", "run_id": run_id})

                for mode, data in schema_agent.stream(
                    {"messages": [HumanMessage(content=query)]},
                    stream_mode=["messages", "updates"],
                    config=config,
                    context=context,
                ):
                    # Cooperative cancellation: checked between graph events.
                    # Stopping between the agent's tool request and the tool's
                    # result would leave a tool call with no answer, which the
                    # model rejects on the next turn, so the history is repaired.
                    if handle.cancel_event.is_set():
                        was_cancelled = True
                        run_registry.repair_orphan_tool_calls(schema_agent, config)
                        yield _sse({"type": "cancelled", "run_id": run_id})
                        break

                    # ─── 1. MESSAGES — stream the agent node's text tokens ──
                    if mode == "messages":
                        token, metadata = data
                        if metadata.get("langgraph_node") != "agent":
                            continue
                        # Some providers stream a list of blocks, not a string.
                        text = llm.text_of(token)
                        if text:
                            final_text += text
                            yield _sse(
                                {
                                    "type": "token",
                                    "kind": "text",
                                    "node": "agent",
                                    "text": text,
                                }
                            )

                    # ─── 2. UPDATES — tool progress + artifact results ──────
                    elif mode == "updates":
                        for node_name, state_update in data.items():
                            if not isinstance(state_update, dict):
                                continue
                            messages = state_update.get("messages", []) or []

                            # Agent requested a tool → emit a progress label.
                            if node_name == "agent":
                                for msg in messages:
                                    for call in getattr(msg, "tool_calls", None) or []:
                                        label = _TOOL_LABELS.get(call["name"])
                                        if label:
                                            yield _sse(
                                                {
                                                    "type": "node_start",
                                                    "node": call["name"],
                                                    "label": label,
                                                }
                                            )

                            # Tool finished → parse artifact JSON, emit result.
                            if node_name == "tools":
                                for msg in messages:
                                    if not isinstance(msg, ToolMessage):
                                        continue
                                    artifact = _parse_artifact(msg.content)
                                    if not artifact:
                                        continue
                                    kind = artifact.get("artifact")
                                    if kind == "schema" and artifact.get("schema"):
                                        latest_schema = artifact["schema"]
                                        yield _sse(
                                            {
                                                "type": "result",
                                                "result_type": "SCHEMA",
                                                "content": {
                                                    "schema_table": json.dumps(latest_schema),
                                                },
                                            }
                                        )
                                    elif kind == "sql" and artifact.get("sql"):
                                        latest_sql = artifact
                                        yield _sse(
                                            {
                                                "type": "result",
                                                "result_type": "SQL",
                                                "content": {
                                                    "sql_table": artifact.get("sql", ""),
                                                    "sql_seed_data": artifact.get("seed_data", ""),
                                                },
                                            }
                                        )

                # ─── 3. FINAL — done + persist + title + indexing ──────────
                # Skipped on cancel: `cancelled` has been sent, and the saved
                # conversation carries the partial work to the next turn.
                if was_cancelled:
                    return

                final_state = schema_agent.get_state(config)
                final_messages = final_state.values.get("messages", []) if final_state else []
                last = final_messages[-1] if final_messages else None
                if not final_text and isinstance(last, AIMessage):
                    final_text = llm.text_of(last)

                if final_text:
                    produced_response = True
                    yield _sse({"type": "done", "text": final_text})

                # Persist the generated artifacts onto the SchemaProject. Missing
                # artifacts fall back to the project's current values so a
                # schema-only or SQL-only turn never wipes the other.
                if produced_response and (latest_schema or latest_sql):
                    schema_json = (
                        json.dumps(latest_schema) if latest_schema else project.schema_json
                    )
                    sql_json = latest_sql.get("sql") if latest_sql else project.sql_json
                    seed_json = latest_sql.get("seed_data") if latest_sql else project.seed_json
                    if schema_json:
                        persist_schema_project(
                            True,
                            project.id,
                            schema_json,
                            sql_json,
                            seed_json,
                        )

                # Title generation on the first successful turn of a new project.
                if new_project and produced_response:
                    try:
                        new_title = generate_chat_title(f"User: {query}\nAssistant: {final_text}")
                        project.name = new_title
                        project.save(update_fields=["name"])
                        yield _sse({"type": "title", "slug": thread_id, "title": new_title})
                    except Exception:
                        logger.exception("Schema-agent title generation failed for %s", thread_id)

                # Mirror the conversation into the search index. Best-effort.
                if produced_response:
                    try:
                        from core.services.search_index import reindex_thread

                        reindex_thread(request.user, "schema", thread_id, final_messages)
                    except Exception:
                        logger.exception("Failed to index schema thread %s for search", thread_id)

                # Post-stream long-term memory extraction. Best-effort.
                if produced_response:
                    try:
                        ltm.extract_and_store(request.user.id, query, final_text)
                    except Exception:
                        logger.exception("Memory extraction failed for schema thread %s", thread_id)

            except Exception as e:
                info = classify_error(e)
                logger.exception(
                    "schema_agent_stream_failed",
                    extra={
                        "run_id": run_id,
                        "user_id": str(request.user.id),
                        "thread_id": thread_id,
                        "agent": "schema",
                        "model": model,
                        "error_code": info.code,
                        "error_class": type(e).__name__,
                        "retryable": info.retryable,
                    },
                )
                yield _sse(info.to_sse(run_id=run_id))

            finally:
                run_registry.unregister(run_id)

                # Drop a brand-new project that never produced a response so it
                # doesn't clutter the sidebar. Runs even on client disconnect.
                # Skipped on cancel: the user may retry on the same project.
                if new_project and not produced_response and not was_cancelled:
                    try:
                        SchemaProject.objects.filter(
                            slug=thread_id,
                            user=request.user,
                        ).delete()
                        ConversationMessage.objects.filter(
                            user=request.user,
                            agent="schema",
                            thread_id=thread_id,
                        ).delete()
                        pg_checkpointer.delete_thread(thread_id)
                        logger.info(
                            "Deleted empty SchemaProject %s after failed first turn",
                            thread_id,
                        )
                    except Exception:
                        logger.exception("Failed to clean up empty SchemaProject %s", thread_id)

        response = StreamingHttpResponse(stream_generator(), content_type="text/event-stream")
        response["Cache-Control"] = "no-cache"
        response["X-Accel-Buffering"] = "no"
        return response

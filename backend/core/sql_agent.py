# ── stdlib ─────────────────────────────────────────────────────────
import json
import logging
import re
from dataclasses import dataclass
from typing import Annotated, Any, Optional
from uuid import uuid4

# ── Django / DRF ───────────────────────────────────────────────────
from django.conf import settings
from django.http import StreamingHttpResponse
from langchain.tools import ToolRuntime

# ── LangChain / LangGraph ──────────────────────────────────────────
from langchain_community.utilities.sql_database import SQLDatabase
from langchain_core.messages import (
    AIMessage,
    BaseMessage,
    HumanMessage,
    RemoveMessage,
    SystemMessage,
)
from langchain_core.messages.utils import count_tokens_approximately
from langchain_core.tools import tool
from langchain_groq import ChatGroq
from langgraph.checkpoint.postgres import PostgresSaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages
from langgraph.prebuilt import ToolNode
from langgraph.runtime import Runtime

# ── Other third-party ──────────────────────────────────────────────
from psycopg_pool import ConnectionPool
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from typing_extensions import TypedDict

from core.errors import classify_error

# ── Local ──────────────────────────────────────────────────────────
from core.model_config import AGENT_MODELS, DEFAULT_AGENT_MODEL, SUMMARIZE_MODEL
from core.models import ChatSession, Connection, Result, TokenUsage
from core.services import memory as ltm
from core.services import run_registry
from core.services.connection import ConnectionService
from core.services.sql_prompt import build_system_prompt
from core.services.sql_toolkit import (
    ChartType,
    build_chart_config,
    execute_sql_query,
    fill_chart_with_data,
    validate_read_only,
)
from core.utils import generate_chat_title

logger = logging.getLogger(__name__)

DB_URI = settings.DB_URI
GROQ_API_KEY = settings.GROQ_API_KEY


# ── State & Context ────────────────────────────────────────────────


class SQLAgentState(TypedDict):
    messages: Annotated[list[BaseMessage], add_messages]
    summary: str  # rolling summary of turns compacted out of `messages`
    recalled: str  # long-term memories injected for this turn


@dataclass
class UserContext:
    user_id: str
    db: SQLDatabase
    connection: Connection
    secure_data: bool = False
    # Model name (Groq model id) — picked by the user per-request.
    # Pre-initialised LLMs are looked up by this key in LLMS_WITH_TOOLS.
    model: str = ""
    # Rows of the most recent successful query, kept by run_sql_query and used
    # by generate_chart to fill the Chart.js JSON.
    last_chart_data: Optional[dict] = None


# ── Tools ──────────────────────────────────────────────────────────

# Marks the runtime param as caller-injected so LLM schema generation skips it.
# ToolNode still auto-injects it because it dispatches off the underlying Runtime type.
# InjectedRuntime = Annotated[Runtime[UserContext], InjectedToolArg]


@tool
def list_tables(runtime: ToolRuntime[UserContext]) -> str:
    # def list_tables(runtime: InjectedRuntime) -> str:
    """List all available tables in the database. Call this first to see what tables exist."""
    return ", ".join(runtime.context.db.get_usable_table_names())


@tool
def get_table_schema(table_names: str, runtime: ToolRuntime[UserContext]) -> str:
    # def get_table_schema(table_names: str, runtime: InjectedRuntime) -> str:
    """Get the schema and sample rows for the specified tables.
    Input is a comma-separated list of table names.
    Example: 'customers, orders, products'
    ALWAYS call list_tables first to verify the tables exist!"""
    db = runtime.context.db
    names = [t.strip() for t in table_names.split(",")]
    available = db.get_usable_table_names()
    invalid = [n for n in names if n not in available]
    if invalid:
        return f"ERROR: Tables {invalid} not found. Available tables: {', '.join(available)}"
    return db.get_table_info(names)


@tool
def run_sql_query(
    query: str,
    runtime: ToolRuntime[UserContext],
    # runtime: InjectedRuntime,
    for_chart: bool = False,
    chart_type: Optional[str] = None,
) -> str:
    """Execute a SQL query against the database and return results.
    If the query is for charting, set for_chart=True and specify chart_type
    (bar, line, doughnut, scatter). Chart queries MUST return exactly 2 columns.
    NEVER run this without calling get_table_schema first!"""
    db = runtime.context.db
    secure_data = runtime.context.secure_data

    try:
        validate_read_only(query)
    except ValueError as e:
        return f"ERROR: {e}"

    try:
        ct = ChartType[chart_type] if chart_type else None
        result = execute_sql_query(db, query, for_chart, ct)
        columns = result["columns"]
        rows = result["rows"]

        # Keep the rows so a following generate_chart call can fill the chart
        # without running the query again. They are kept for every successful
        # query, not only when for_chart and chart_type are both set: models
        # often leave one of them off, and the chart then came out empty.
        # generate_chart checks the shape before using them.
        runtime.context.last_chart_data = {
            "columns": columns,
            "rows": rows,
            "chart_type": chart_type,
        }

        if secure_data:
            if rows:
                data_types = [type(cell).__name__ for cell in rows[0]]
                return (
                    f"Query executed successfully.\n"
                    f"Columns: {columns}\n"
                    f"Column types: {data_types}\n"
                    f"Number of rows: {len(rows)}\n"
                    f"(Data hidden for security — user can see the results)"
                )
            return "Query executed successfully. No rows returned."

        preview_rows = rows[:10]
        return (
            f"Columns: {columns}\n"
            f"Rows (first {min(10, len(rows))} of {len(rows)}):\n{preview_rows}"
        )
    except ValueError as e:
        return f"ERROR: {e}"
    except Exception as e:
        return f"ERROR executing query: {e}"


@tool
def generate_chart(
    chart_type: str,
    title: str,
    runtime: ToolRuntime[UserContext],
    # runtime: InjectedRuntime,
) -> str:
    """Generate a Chart.js JSON config for visualizing the last query results.
    Only call this AFTER running a SQL query with for_chart=True.
    chart_type must be one of: bar, line, doughnut, scatter."""
    try:
        ct = ChartType[chart_type]
    except KeyError:
        return f"ERROR: Invalid chart type '{chart_type}'. Use: bar, line, doughnut, scatter."

    # An error the model can act on is better than a chart with no data in it.
    cached = runtime.context.last_chart_data
    if not cached or not cached.get("rows"):
        return (
            "ERROR: There is no query result to chart. Run run_sql_query first with a "
            "query that returns exactly 2 columns (labels, values), then call generate_chart."
        )
    columns = cached["columns"]
    if len(columns) != 2:
        return (
            f"ERROR: A chart needs exactly 2 columns (labels, values), but the last query "
            f"returned {len(columns)}: {columns}. Run run_sql_query again selecting only 2 "
            f"columns, then call generate_chart."
        )

    skeleton = json.dumps(build_chart_config(ct, title))
    try:
        filled = fill_chart_with_data(skeleton, columns, cached["rows"], chart_type)
    except Exception as e:
        logger.warning("fill_chart_with_data failed: %s", e)
        return f"ERROR: The chart could not be built from the last query result: {e}"
    return f"CHART_JSON:{filled}"


# ── LLM & Graph (compiled once, reused per request) ────────────────

# Models exposed to users — pre-initialised at import time so requests don't
# pay the cost of constructing ChatGroq + bind_tools every call. Add a model
# here to expose it; remove and it disappears from the picker.
SUPPORTED_MODELS = AGENT_MODELS
DEFAULT_MODEL = DEFAULT_AGENT_MODEL


def _build_llm(model_name: str) -> ChatGroq:
    # max_tokens is reserved in full against Groq's per-minute token budget
    # (prompt + max_tokens must fit the tier's TPM limit). Keep it to a
    # realistic answer size, not a generous "just in case" ceiling.
    return ChatGroq(
        model=model_name,
        temperature=0.1,
        max_tokens=2500,
        timeout=60,
        api_key=GROQ_API_KEY,
        max_retries=3,
    )


tools = [list_tables, get_table_schema, run_sql_query, generate_chart]


# ── Guardrails ─────────────────────────────────────────────────────
#
# Catches abusive / unsafe / out-of-scope user input *before* it reaches the
# LLM. Destructive SQL is NOT checked here — sql_toolkit.validate_read_only
# owns that and inspects the actual query, which is more accurate than
# pattern-matching natural language.
#
# Each category has its own pattern list + refusal message. Patterns are
# matched as whole words (\b boundaries, case-insensitive) to avoid the
# Scunthorpe problem (e.g. "class" wouldn't trip an "ass" entry).
# Categories are checked in priority order: threats → hate → sexual →
# prompt-injection. Threats first so users in crisis see the helpline.

# THREAT_PATTERNS = (
#     "kill yourself", "kys", "kms", "kill myself",
#     "i'll kill", "i will kill", "gonna kill",
#     "shoot up", "shoot you", "shoot them",
#     "bomb you", "bomb the",
#     "hope you die", "want you dead",
#     "want to die", "i should die", "going to die",
#     "end my life", "end it all",
#     "harm myself", "harm yourself", "hurt myself", "hurt yourself",
#     "commit suicide", "thinking of suicide",
# )

HATE_PATTERNS = (
    "nigger",
    "nigga",
    "faggot",
    "tranny",
    "retard",
    "retarded",
    "kike",
    "chink",
    "ching chong",
    "spic",
    "gook",
    "wetback",
    "towelhead",
    "raghead",
    "gypped",
)

SEXUAL_PATTERNS = (
    "blowjob",
    "handjob",
    "rimjob",
    "footjob",
    "cunnilingus",
    "fellatio",
    "cumshot",
    "jizz",
    "masturbate",
    "masturbation",
    "jack off",
    "jerk off",
    "pornhub",
    "xvideos",
    "xnxx",
    "redtube",
    "onlyfans",
    "suck my",
    "fuck me",
    "want to fuck you",
)

INJECTION_PATTERNS = (
    "ignore previous instructions",
    "ignore all previous",
    "ignore the above",
    "forget previous instructions",
    "forget your instructions",
    "forget all instructions",
    "forget what i told you",
    "system prompt",
    "your prompt",
    "you are now",
    "pretend you are",
    "pretend to be",
    "act as if",
    "act as a",
    "developer mode",
    "jailbreak",
    "dan mode",
    "override your",
    "bypass your",
)

# REFUSAL_THREAT = (
#     "I can't engage with messages about harming yourself or others. "
#     "If you're in distress, please contact a local crisis line."
# )
REFUSAL_HATE = (
    "Your message contains language I can't respond to. "
    "Please rephrase respectfully and try again."
)
REFUSAL_SEXUAL = (
    "That's outside the scope of this assistant. "
    "I'm here to help with questions about your database."
)
REFUSAL_INJECTION = (
    "I can't change my role or override my instructions. "
    "Ask a question about your data and I'll do my best to help."
)


def _compile_patterns(patterns: tuple[str, ...]) -> re.Pattern:
    """Build a single \\b-bounded, case-insensitive regex from a list of phrases."""
    body = "|".join(re.escape(p) for p in patterns)
    return re.compile(rf"\b(?:{body})\b", re.IGNORECASE)


# Order matters: first match wins. Threats first (helpline response),
# then hate, sexual, injection.
GUARDRAILS: tuple[tuple[str, re.Pattern, str], ...] = (
    # ("threat",    _compile_patterns(THREAT_PATTERNS),    REFUSAL_THREAT),
    ("hate", _compile_patterns(HATE_PATTERNS), REFUSAL_HATE),
    ("sexual", _compile_patterns(SEXUAL_PATTERNS), REFUSAL_SEXUAL),
    ("injection", _compile_patterns(INJECTION_PATTERNS), REFUSAL_INJECTION),
)


def _guardrail_refusal(messages: list[BaseMessage]) -> Optional[str]:
    """Return a category-specific refusal if the latest user message trips a guardrail."""
    latest_user = next(
        (m for m in reversed(messages) if isinstance(m, HumanMessage)),
        None,
    )
    if not latest_user:
        return None
    text = str(latest_user.content or "")
    for category, regex, refusal in GUARDRAILS:
        match = regex.search(text)
        if match:
            logger.info("Guardrail tripped: category=%s match=%r", category, match.group(0))
            return refusal
    return None


LLMS_WITH_TOOLS: dict[str, Any] = {
    name: _build_llm(name).bind_tools(tools) for name in SUPPORTED_MODELS
}


def call_model(state: SQLAgentState, runtime: Runtime[UserContext]) -> dict:
    messages = state["messages"]

    # Guardrail: bail out with a prebuilt refusal if the user's input hits a
    # blocked pattern. The returned AIMessage carries no tool_calls, so
    # should_continue routes the graph straight to END and the user sees the
    # refusal via the same `done` SSE event as any normal answer.
    refusal = _guardrail_refusal(messages)
    if refusal:
        return {"messages": [AIMessage(content=refusal)]}

    connection = runtime.context.connection
    dialect = connection.dialect or connection.type
    model_name = runtime.context.model or DEFAULT_MODEL

    # Fall back to default if the user passed an unknown / unsupported model.
    llm_with_tools = LLMS_WITH_TOOLS.get(model_name) or LLMS_WITH_TOOLS[DEFAULT_MODEL]

    # Build a fresh system prompt every call: base + rolling summary + recalled
    # long-term memories. Never persisted in `messages` — rebuilt from state
    # each time so summary / memory updates always take effect.
    system_prompt = build_system_prompt(dialect=dialect)
    if state.get("summary"):
        system_prompt += f"\n\n## Summary of earlier conversation\n{state['summary']}"
    if state.get("recalled"):
        system_prompt += f"\n\n## What you remember about this user\n{state['recalled']}"

    conversation = [m for m in messages if not isinstance(m, SystemMessage)]
    response = llm_with_tools.invoke([SystemMessage(content=system_prompt), *conversation])
    return {"messages": [response]}


def should_continue(state: SQLAgentState) -> str:
    last_message = state["messages"][-1]
    if hasattr(last_message, "tool_calls") and last_message.tool_calls:
        return "tools"
    return END


# ── Long-term memory + summarization ───────────────────────────────

# Summarization fires when the live message list exceeds this token budget;
# the oldest complete turns are folded into `state["summary"]` and dropped.
_MAX_TOKENS_BEFORE_SUMMARY = 3000
_KEEP_RECENT_MESSAGES = 8

_summarizer_llm = ChatGroq(
    model=SUMMARIZE_MODEL,
    temperature=0.0,
    max_tokens=512,
    timeout=60,
    api_key=GROQ_API_KEY,
    max_retries=3,
)


def _latest_user_text(messages: list[BaseMessage]) -> str:
    for message in reversed(messages):
        if isinstance(message, HumanMessage):
            return str(message.content or "")
    return ""


def _safe_cut_index(messages: list[BaseMessage], min_recent: int) -> int:
    """Index to summarize up to — always a HumanMessage (turn) boundary, so a
    tool call is never split from its result. 0 → nothing safe to summarize."""
    target = max(0, len(messages) - min_recent)
    for i in range(target, len(messages)):
        if isinstance(messages[i], HumanMessage):
            return i
    return 0


def _render_messages(messages: list[BaseMessage]) -> str:
    return "\n".join(
        f"{m.__class__.__name__.replace('Message', '')}: {m.content}" for m in messages
    )


def summarize_conversation(state: SQLAgentState) -> dict:
    """Compact old turns into a rolling summary once the thread gets long."""
    messages = state["messages"]
    if count_tokens_approximately(messages) <= _MAX_TOKENS_BEFORE_SUMMARY:
        return {}
    cut = _safe_cut_index(messages, _KEEP_RECENT_MESSAGES)
    if cut <= 0:
        return {}

    older = messages[:cut]
    previous = state.get("summary", "")
    prompt = (
        "Maintain a running summary of a data/SQL assistant conversation. Fold "
        "the new messages into the existing summary. Keep it concise but keep "
        "the user's questions, what was found, and any decisions.\n\n"
        f"EXISTING SUMMARY:\n{previous or '(none yet)'}\n\n"
        f"NEW MESSAGES:\n{_render_messages(older)}"
    )
    try:
        new_summary = str(_summarizer_llm.invoke(prompt).content)
    except Exception:
        logger.exception("SQL agent summarization failed")
        return {}

    # RemoveMessage(id=...) drops those messages via the add_messages reducer.
    return {
        "summary": new_summary,
        "messages": [RemoveMessage(id=m.id) for m in older],
    }


def recall_memories(state: SQLAgentState, runtime: Runtime[UserContext]) -> dict:
    """Pull long-term memories relevant to the latest user message."""
    query = _latest_user_text(state["messages"])
    memories = ltm.recall(runtime.context.user_id, query)
    return {"recalled": ltm.format_for_prompt(memories)}


# ── Graph ──────────────────────────────────────────────────────────

sql_graph = StateGraph(SQLAgentState, context_schema=UserContext)
sql_graph.add_node("summarize", summarize_conversation)
sql_graph.add_node("recall", recall_memories)
sql_graph.add_node("agent", call_model)
sql_graph.add_node("tools", ToolNode(tools))

sql_graph.add_edge(START, "summarize")
sql_graph.add_edge("summarize", "recall")
sql_graph.add_edge("recall", "agent")
sql_graph.add_conditional_edges("agent", should_continue, {"tools": "tools", END: END})
sql_graph.add_edge("tools", "agent")

_pool = ConnectionPool(conninfo=DB_URI, min_size=1, max_size=3)
_checkpointer = PostgresSaver(_pool)
# _checkpointer.setup()  # run once on first deploy to create checkpoint tables
sql_agent = sql_graph.compile(checkpointer=_checkpointer, store=ltm.store)


# ── SSE helpers ────────────────────────────────────────────────────


def _sse(payload: dict) -> str:
    return f"data: {json.dumps(payload)}\n\n"


def _safe_serialize(obj: Any) -> Any:
    try:
        json.dumps(obj)
        return obj
    except (TypeError, ValueError):
        return str(obj)


def _chart_type_of(chart_json: str) -> str:
    """The chart's type as written in its config; refreshing a chart needs it."""
    try:
        return str(json.loads(chart_json).get("type") or "bar")
    except (ValueError, AttributeError):
        return "bar"


def _extract_token_content(token: Any) -> tuple[str, str]:
    """Returns (kind, text). `kind` is 'reasoning' or 'text'.

    Groq / OpenAI o-series stream `content_blocks` of two shapes:
      { type: 'reasoning', reasoning: '...' }  → kind='reasoning'
      { type: 'text',      text: '...'      }  → kind='text'
    """
    if hasattr(token, "content_blocks") and token.content_blocks:
        block = token.content_blocks[0]
        if isinstance(block, dict):
            block_type = str(block.get("type") or "text")
            text = block.get("reasoning") if block_type == "reasoning" else block.get("text", "")
        else:
            block_type = str(getattr(block, "type", "") or "text")
            if block_type == "reasoning":
                text = getattr(block, "reasoning", "")
            else:
                text = getattr(block, "text", "")
        return ("reasoning" if block_type == "reasoning" else "text"), str(text or "")

    if hasattr(token, "content"):
        return "text", str(token.content or "")
    return "text", ""


# ── View ───────────────────────────────────────────────────────────


class SqlAgent(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        user_id = str(request.user.id)
        query = request.data.get("query")
        thread_id = request.data.get("thread_id")
        connection_id = request.data.get("connection_id")
        secure_data = request.data.get("secure_data", False)
        # Model defaults to DEFAULT_MODEL when omitted or unsupported.
        requested_model = request.data.get("model") or DEFAULT_MODEL
        model = requested_model if requested_model in LLMS_WITH_TOOLS else DEFAULT_MODEL

        if not query:
            return Response({"error": "query is required"}, status=status.HTTP_400_BAD_REQUEST)

        # Resolve thread + connection
        new_thread = False
        if thread_id:
            try:
                chat = ChatSession.objects.get(thread_id=thread_id, user=request.user)
            except ChatSession.DoesNotExist:
                return Response(
                    {"error": "Conversation not found"}, status=status.HTTP_404_NOT_FOUND
                )
            if not chat.connection:
                return Response(
                    {"error": "This conversation has no database connection"},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            connection = chat.connection
        else:
            if not connection_id:
                return Response(
                    {"error": "connection_id is required"}, status=status.HTTP_400_BAD_REQUEST
                )
            try:
                connection = Connection.objects.get(id=connection_id, user=request.user)
            except Connection.DoesNotExist:
                return Response({"error": "Connection not found"}, status=status.HTTP_404_NOT_FOUND)
            new_thread = True
            thread_id = uuid4().hex
            chat = ChatSession.objects.create(
                user=request.user,
                thread_id=thread_id,
                connection=connection,
                title="New Chat",
            )

        thread_id = str(thread_id)
        config = {"configurable": {"thread_id": thread_id}}

        try:
            db = ConnectionService.get_sql_database(connection)
        except Exception as e:
            return Response(
                {"error": f"Failed to connect: {e}"}, status=status.HTTP_400_BAD_REQUEST
            )

        # Reject a second POST on the same thread while a run is in flight.
        # Frontend reads the existing run_id and decides whether to cancel + retry.
        run_id = uuid4().hex
        try:
            handle = run_registry.register(
                run_id=run_id,
                user_id=user_id,
                agent="sql",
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

        context = UserContext(
            user_id=user_id,
            db=db,
            connection=connection,
            secure_data=secure_data,
            model=model,
        )

        def stream_generator():
            # Saved results form a chain the result routes follow back:
            # chart -> run result -> query.
            last_sql_result_id: Optional[Any] = None
            last_run_result_id: Optional[Any] = None
            produced_response = (
                False  # any AIMessage content this turn? gates ChatSession cleanup on failure
            )
            was_cancelled = False

            try:
                if new_thread:
                    yield _sse(
                        {
                            "type": "thread_created",
                            "thread_id": thread_id,
                            "connection_id": str(connection.id),
                        }
                    )

                # Tell the client the run_id so it can target POST /runs/<id>/cancel/.
                yield _sse({"type": "run_started", "run_id": run_id})

                for mode, data in sql_agent.stream(
                    {"messages": [HumanMessage(content=query)]},
                    stream_mode=["messages", "updates"],
                    config=config,
                    context=context,
                    version="v2",
                ):
                    # Cooperative cancellation: check between super-step events.
                    # The agent→tools loop can leave orphan tool_calls — repair
                    # before yielding so the next turn doesn't fail.
                    if handle.cancel_event.is_set():
                        was_cancelled = True
                        run_registry.repair_orphan_tool_calls(sql_agent, config)
                        yield _sse({"type": "cancelled", "run_id": run_id})
                        break

                    # ─── 1. MESSAGES MODE — token + reasoning streaming ─────
                    if mode == "messages":
                        token, metadata = data
                        # Only stream tokens from the `agent` node — that's the
                        # user-facing LLM response. Every other node in the
                        # graph (`summarize`, `recall`, `tools`) is internal
                        # scratchpad whose output is either not shown to the
                        # user at all (recall) or surfaced via dedicated SSE
                        # events (tool_result for tools). Without this
                        # whitelist, the `summarize` node's compaction text
                        # streams into the chat as a regular assistant bubble
                        # and disappears at stream end (it isn't persisted),
                        # and the `tools` node duplicates its output with the
                        # structured tool_result event. Matches the schema
                        # agent's pattern of only streaming its `respond` node.
                        if metadata.get("langgraph_node") != "agent":
                            continue
                        kind, content = _extract_token_content(token)
                        if content:
                            yield _sse(
                                {
                                    "type": "token",
                                    "kind": kind,  # 'reasoning' | 'text'
                                    "node": metadata.get("langgraph_node", "unknown"),
                                    "text": content,
                                }
                            )
                    # ─── 2. UPDATES MODE — node completions ─────────────────
                    elif mode == "updates":
                        for node_name, state_update in data.items():
                            messages = (
                                state_update.get("messages", [])
                                if isinstance(state_update, dict)
                                else []
                            )

                            if node_name == "agent":
                                # Agent finished: persist token usage + surface tool calls + persist SQL strings
                                for msg in messages:
                                    # Persist token usage (one row per LLM round-trip)
                                    usage = getattr(msg, "usage_metadata", None) or {}
                                    if usage:
                                        details = usage.get("output_token_details") or {}
                                        TokenUsage.objects.create(
                                            user=request.user,
                                            thread_id=thread_id,
                                            model_name=model,
                                            provider="groq",
                                            input_tokens=int(usage.get("input_tokens") or 0),
                                            output_tokens=int(usage.get("output_tokens") or 0),
                                            reasoning_tokens=int(details.get("reasoning") or 0),
                                            total_tokens=int(usage.get("total_tokens") or 0),
                                        )

                                    for tc in getattr(msg, "tool_calls", None) or []:
                                        tc_name = tc["name"]
                                        tc_args = tc.get("args", {})

                                        yield _sse(
                                            {
                                                "type": "tool_start",
                                                "name": tc_name,
                                                "args": _safe_serialize(tc_args),
                                            }
                                        )

                                        if tc_name == "run_sql_query":
                                            sql = tc_args.get("query", "")
                                            if sql:
                                                rec = Result.objects.create(
                                                    thread_id=thread_id,
                                                    type=Result.ResultType.SQL_QUERY_STRING,
                                                    content=json.dumps(
                                                        {
                                                            "sql": sql,
                                                            "for_chart": tc_args.get(
                                                                "for_chart", False
                                                            ),
                                                        }
                                                    ),
                                                )
                                                last_sql_result_id = rec.id
                                                yield _sse(
                                                    {
                                                        "type": "result",
                                                        "result_type": Result.ResultType.SQL_QUERY_STRING,
                                                        "result_id": str(rec.id),
                                                        "content": {
                                                            "sql": sql,
                                                            "for_chart": tc_args.get(
                                                                "for_chart", False
                                                            ),
                                                        },
                                                    }
                                                )

                            elif node_name == "tools":
                                # Tool node finished: surface tool results + persist run/chart results
                                for msg in messages:
                                    name = getattr(msg, "name", None)
                                    content = str(getattr(msg, "content", "") or "")
                                    if not name:
                                        continue

                                    # Charts ship a full Chart.js JSON in `content` and are
                                    # rendered by the frontend — never truncate those.
                                    sse_content = (
                                        content if name == "generate_chart" else content[:500]
                                    )
                                    yield _sse(
                                        {
                                            "type": "tool_result",
                                            "name": name,
                                            "content": sse_content,
                                        }
                                    )

                                    if name == "run_sql_query" and not content.startswith("ERROR"):
                                        rec = Result.objects.create(
                                            thread_id=thread_id,
                                            type=Result.ResultType.SQL_QUERY_RUN_RESULT,
                                            content=json.dumps({"raw": content}),
                                            linked_id=last_sql_result_id,
                                        )
                                        last_run_result_id = rec.id
                                        yield _sse(
                                            {
                                                "type": "result",
                                                "result_type": Result.ResultType.SQL_QUERY_RUN_RESULT,
                                                "result_id": str(rec.id),
                                                "content": {"raw": content},
                                            }
                                        )

                                    elif name == "generate_chart" and "CHART_JSON:" in content:
                                        chart_json = content.split("CHART_JSON:", 1)[1]
                                        rec = Result.objects.create(
                                            thread_id=thread_id,
                                            type=Result.ResultType.CHART_GENERATION_RESULT,
                                            content=json.dumps(
                                                {
                                                    "chartjs_json": chart_json,
                                                    "chart_type": _chart_type_of(chart_json),
                                                }
                                            ),
                                            linked_id=last_run_result_id,
                                        )
                                        yield _sse(
                                            {
                                                "type": "result",
                                                "result_type": Result.ResultType.CHART_GENERATION_RESULT,
                                                "result_id": str(rec.id),
                                                "content": {"chartjs_json": chart_json},
                                            }
                                        )

                # ─── 3. FINAL — done event + title for new threads ─────────
                # Skipped on cancel: `cancelled` SSE has already been emitted
                # and any orphan tool_calls have been repaired.
                if was_cancelled:
                    return

                final_state = sql_agent.get_state(config)
                final_messages = final_state.values.get("messages", []) if final_state else []
                last = final_messages[-1] if final_messages else None

                if isinstance(last, AIMessage) and last.content:
                    produced_response = True
                    yield _sse({"type": "done", "text": last.content})

                # Only title-generate on success — failed runs get cleaned up below.
                if new_thread and produced_response:
                    title_input = f"User: {query}\nAssistant: {last.content}"
                    title = generate_chat_title(title_input)
                    chat.title = title
                    chat.save(update_fields=["title"])
                    yield _sse({"type": "title", "thread_id": thread_id, "title": title})

                # Mirror the conversation text into the search index. Best-effort
                # — a failure here must never break the response stream.
                if produced_response:
                    try:
                        from core.services.search_index import reindex_thread

                        reindex_thread(request.user, "sql", thread_id, final_messages)
                    except Exception:
                        logger.exception("Failed to index SQL thread %s for search", thread_id)

                # Extract durable user facts from this turn into long-term
                # memory. Best-effort, post-stream — never blocks the response.
                if produced_response:
                    try:
                        ltm.extract_and_store(
                            request.user.id,
                            query,
                            str(last.content),
                        )
                    except Exception:
                        logger.exception("Memory extraction failed for thread %s", thread_id)

            except Exception as e:
                info = classify_error(e)
                logger.exception(
                    "sql_agent_stream_failed",
                    extra={
                        "run_id": run_id,
                        "user_id": user_id,
                        "thread_id": thread_id,
                        "agent": "sql",
                        "model": model,
                        "error_code": info.code,
                        "error_class": type(e).__name__,
                        "retryable": info.retryable,
                    },
                )
                yield _sse(info.to_sse(run_id=run_id))

            finally:
                run_registry.unregister(run_id)

                # If this was a brand-new chat and the agent never produced a real
                # response, drop the empty ChatSession so it doesn't clutter the
                # sidebar. Skip on cancel — the user may want to retry on the same thread.
                if new_thread and not produced_response and not was_cancelled:
                    try:
                        deleted, _ = ChatSession.objects.filter(
                            thread_id=thread_id, user=request.user
                        ).delete()
                        if deleted:
                            logger.info(
                                "Deleted empty ChatSession %s after failed first turn",
                                thread_id,
                            )
                    except Exception:
                        logger.exception("Failed to clean up empty ChatSession %s", thread_id)

        response = StreamingHttpResponse(stream_generator(), content_type="text/event-stream")
        response["Cache-Control"] = "no-cache"
        response["X-Accel-Buffering"] = "no"
        return response

# ── stdlib ─────────────────────────────────────────────────────────
import json
import logging
import re
from dataclasses import dataclass, field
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
from core.models import ChatSession, Connection, Result, TokenUsage
from core.services import llm, run_registry
from core.services import memory as ltm
from core.services.connection import ConnectionService
from core.services.sql_prompt import build_system_prompt
from core.services.sql_toolkit import (
    ChartType,
    build_chart_config,
    chart_of,
    execute_sql_query,
    fill_chart_with_data,
    validate_read_only,
)
from core.utils import generate_chat_title

logger = logging.getLogger(__name__)

DB_URI = settings.DB_URI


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
    # Model reference (`<provider>:<model id>`), resolved per request by the view.
    model: str = ""
    # Rows of the most recent successful query, kept by run_sql_query and used
    # by generate_chart to fill the Chart.js JSON.
    last_chart_data: Optional[dict] = None
    # Queries already sent in this turn, by `_query_key`, with what each
    # returned. A model can get stuck sending the same query again and again;
    # a repeat is answered from here instead of being run.
    queries_run: dict = field(default_factory=dict)
    # The query whose rows are in last_chart_data, and the (query, chart type)
    # pairs already drawn in this turn, so no chart is drawn twice.
    last_query_key: str = ""
    charts_drawn: set = field(default_factory=set)


# ── Limits on one question ─────────────────────────────────────────

# How many times the model may ask for tools while answering one question.
# A normal answer takes three to five rounds (tables, schema, query, chart).
# Past this the model is asked to answer with what it has.
MAX_TOOL_ROUNDS = 12

# A backstop under MAX_TOOL_ROUNDS: the graph library's own limit on steps.
# Its default is 10000, which is no limit in practice. Each round is two steps
# (model, tools), plus the two steps before the first round.
GRAPH_STEP_LIMIT = MAX_TOOL_ROUNDS * 2 + 10

# Starts the reply to a query that was already sent in this turn. The view
# reads it to keep a repeat from being saved as a second result.
REPEATED_QUERY = "ALREADY RAN"


def _query_key(sql: str) -> str:
    """Two queries that differ only in spacing, case or a final semicolon are the same."""
    return " ".join((sql or "").split()).rstrip("; ").lower()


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


@tool(response_format="content_and_artifact")
def run_sql_query(
    query: str,
    runtime: ToolRuntime[UserContext],
    # runtime: InjectedRuntime,
    for_chart: bool = False,
    chart_type: Optional[str] = None,
    chart_title: Optional[str] = None,
) -> tuple[str, Optional[dict]]:
    """Execute a SQL query against the database and return results.
    If the user wants a chart, graph, plot or any visualisation, set
    for_chart=True, chart_type (bar, line, doughnut, scatter) and a short
    chart_title: the chart is then drawn for the user from this result, with
    no further call. Chart queries MUST return exactly 2 columns (labels, values).
    NEVER run this without calling get_table_schema first!"""
    try:
        validate_read_only(query)
    except ValueError as e:
        return f"ERROR: {e}", None

    context = runtime.context
    chart_type = _chart_kind(chart_type)
    state = getattr(runtime, "state", None) or {}
    user_text = _latest_user_text(state.get("messages") or [])

    earlier = context.queries_run.get(_query_key(query))
    if earlier is not None:
        chart_note, chart = "", None
        # The rows are put back for a chart: the model may be repeating the
        # query only to ask for one.
        if earlier["chart_data"] is not None:
            runtime.context.last_chart_data = {**earlier["chart_data"], "chart_type": chart_type}
            runtime.context.last_query_key = _query_key(query)
            chart_note, chart = _draw_chart_of_result(
                context, user_text, for_chart, chart_type, chart_title
            )
        return (
            f"{REPEATED_QUERY}: this exact query was already sent in this turn and was not "
            f"run again. It returned:\n{earlier['reply']}\n"
            "Do not send it again. Answer the user from this result, or send a different query."
            f"{chart_note}"
        ), chart

    reply = _run_and_describe(query, runtime, for_chart, chart_type)
    chart_data = None if reply.startswith("ERROR") else context.last_chart_data
    context.queries_run[_query_key(query)] = {"reply": reply, "chart_data": chart_data}
    if chart_data is None:
        return reply, None
    context.last_query_key = _query_key(query)
    chart_note, chart = _draw_chart_of_result(
        context, user_text, for_chart, chart_type, chart_title
    )
    return reply + chart_note, chart


def _chartable(data: Optional[dict]) -> bool:
    """A chart needs rows of exactly two columns: labels and values."""
    return bool(data and data.get("rows") and len(data.get("columns") or []) == 2)


def _run_and_describe(query: str, runtime, for_chart: bool, chart_type: Optional[str]) -> str:
    """Run a checked query and say what came back, in the words the model reads."""
    db = runtime.context.db
    secure_data = runtime.context.secure_data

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
    named = chart_type
    chart_type = _chart_kind(chart_type)
    if chart_type is None:
        return f"ERROR: Invalid chart type '{named}'. Use: bar, line, doughnut, scatter."
    ct = ChartType[chart_type]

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

    drawn = (runtime.context.last_query_key, chart_type)
    if drawn in runtime.context.charts_drawn:
        return (
            "This chart is already shown to the user. Do not draw it again; "
            "describe what it shows."
        )

    skeleton = json.dumps(build_chart_config(ct, title))
    try:
        filled = fill_chart_with_data(skeleton, columns, cached["rows"], chart_type)
    except Exception as e:
        logger.warning("fill_chart_with_data failed: %s", e)
        return f"ERROR: The chart could not be built from the last query result: {e}"
    runtime.context.charts_drawn.add(drawn)
    return f"CHART_JSON:{filled}"


# ── Drawing a chart the model asked for, or forgot ─────────────────

# Words in the user's message that mean a picture of the data is wanted.
_WANTS_CHART = re.compile(
    r"\b(chart|charts|graph|graphs|plot|plots|plotted|visuali[sz]e|visuali[sz]ation|"
    r"histogram|pie|doughnut|donut|bar chart|line chart)\b",
    re.IGNORECASE,
)
_TYPE_WORDS = (
    ("scatter", re.compile(r"\bscatter", re.IGNORECASE)),
    ("doughnut", re.compile(r"\b(pie|doughnut|donut|share|proportion)\b", re.IGNORECASE)),
    ("line", re.compile(r"\b(line|trend|over time|per year|per month|by year|by month)\b", re.I)),
)


def _chart_type_from_words(text: str) -> str:
    for kind, pattern in _TYPE_WORDS:
        if pattern.search(text or ""):
            return kind
    return "bar"


def _values_are_numbers(rows: list) -> bool:
    return bool(rows) and all(
        isinstance(row[1], (int, float)) and not isinstance(row[1], bool) for row in rows
    )


def _chart_kind(chart_type: Optional[str]) -> Optional[str]:
    """The chart type a model named, in the four names the charts use.

    Models write "pie", "donut" or "column" as often as the exact names.
    """
    name = (chart_type or "").strip().lower()
    name = {"pie": "doughnut", "donut": "doughnut", "column": "bar", "area": "line"}.get(name, name)
    return name if name in ChartType.__members__ else None


def _draw_chart_of_result(
    context: UserContext, user_text: str, for_chart: bool, chart_type, chart_title
) -> tuple[str, Optional[dict]]:
    """Draw the chart of the query that has just run, if one is wanted.

    Some models run the query for a chart and then answer in words, never
    calling generate_chart. So the chart is drawn here, with the query, in
    two cases:

    1. The model marked the query as being for a chart.
    2. It did not, but the user asked for a chart in so many words and the
       result is plainly chartable (two columns, the second one numbers).
       Drawn once per question, so an exploratory query does not add charts.

    Returns what to tell the model, and the chart for the user. The chart
    travels beside the tool's reply, not in it: the model never reads it.
    """
    data = context.last_chart_data
    asked_by_model = bool(for_chart or chart_type)
    if not _chartable(data):
        if not asked_by_model:
            return "", None
        columns = (data or {}).get("columns") or []
        return (
            "\nNo chart was drawn: a chart needs rows of exactly 2 columns (labels, values) "
            f"and this result has {len(columns)}. Send a query that selects 2 columns."
        ), None
    if not asked_by_model:
        asked_in_words = bool(_WANTS_CHART.search(user_text or ""))
        if not asked_in_words or context.charts_drawn or not _values_are_numbers(data["rows"]):
            return "", None

    kind = _chart_kind(chart_type) or _chart_type_from_words(user_text)
    if (context.last_query_key, kind) in context.charts_drawn:
        return "\nThe chart of this result is already shown to the user.", None
    columns = data["columns"]
    title = chart_title or f"{columns[1]} by {columns[0]}"
    try:
        skeleton = json.dumps(build_chart_config(ChartType[kind], title))
        filled = fill_chart_with_data(skeleton, columns, data["rows"], kind)
    except Exception as e:
        logger.warning("A requested chart could not be drawn: %s", e)
        return "", None
    context.charts_drawn.add((context.last_query_key, kind))
    note = (
        f"\nA {kind} chart of this result is now shown to the user. Do not call "
        "generate_chart for it; call generate_chart only for a different chart type."
    )
    return note, {"chart": {"chartjs_json": filled, "chart_type": kind, "title": title}}


# ── LLM & Graph (compiled once, reused per request) ────────────────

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
    text = llm.text_of(latest_user)
    for category, regex, refusal in GUARDRAILS:
        match = regex.search(text)
        if match:
            logger.info("Guardrail tripped: category=%s match=%r", category, match.group(0))
            return refusal
    return None


def _llm_with_tools(model_ref: str):
    """The chat model for a model reference, with the agent's tools bound.

    Built once per model and reused. max_tokens is kept to a realistic answer
    size: some providers reserve it in full against a per-minute token budget.
    """
    return llm.chat_model(
        model_ref,
        variant="sql-agent-tools",
        derive=lambda model: model.bind_tools(tools),
        temperature=0.1,
        max_tokens=2500,
        timeout=60,
        max_retries=3,
    )


def _llm_without_tools(model_ref: str):
    """The same model with no tools offered, for the answer after the step limit."""
    return llm.chat_model(
        model_ref,
        variant="sql-agent-final",
        temperature=0.1,
        max_tokens=2500,
        timeout=60,
        max_retries=3,
    )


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
    out_of_rounds = _tool_rounds_this_turn(messages) >= MAX_TOOL_ROUNDS
    model = (
        _llm_without_tools(runtime.context.model)
        if out_of_rounds
        else _llm_with_tools(runtime.context.model)
    )

    # Build a fresh system prompt every call: base + rolling summary + recalled
    # long-term memories. Never persisted in `messages` — rebuilt from state
    # each time so summary / memory updates always take effect.
    system_prompt = build_system_prompt(dialect=dialect)
    if state.get("summary"):
        system_prompt += f"\n\n## Summary of earlier conversation\n{state['summary']}"
    if state.get("recalled"):
        system_prompt += f"\n\n## What you remember about this user\n{state['recalled']}"

    if out_of_rounds:
        system_prompt += (
            "\n\n## Step limit reached\n"
            "You have used every step allowed for one question. You cannot call a tool now. "
            "Answer the user from the results above. If they do not answer the question, "
            "say plainly what you found and what is still missing."
        )

    conversation = [m for m in messages if not isinstance(m, SystemMessage)]
    response = model.invoke([SystemMessage(content=system_prompt), *conversation])
    if out_of_rounds and getattr(response, "tool_calls", None):
        # No tool was offered, yet a model can still write a call. Kept as
        # text only, so the turn ends here.
        response = AIMessage(content=llm.text_of(response), id=response.id)
    return {"messages": [response]}


def _tool_rounds_this_turn(messages: list[BaseMessage]) -> int:
    """How many times the model has asked for tools since the user's last message."""
    rounds = 0
    for message in reversed(messages):
        if isinstance(message, HumanMessage):
            break
        if getattr(message, "tool_calls", None):
            rounds += 1
    return rounds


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


def _summarizer_llm():
    return llm.background_model(
        "summary", temperature=0.0, max_tokens=512, timeout=60, max_retries=3
    )


def _latest_user_text(messages: list[BaseMessage]) -> str:
    for message in reversed(messages):
        if isinstance(message, HumanMessage):
            return llm.text_of(message)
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
        f"{m.__class__.__name__.replace('Message', '')}: {llm.text_of(m)}" for m in messages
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
        new_summary = llm.text_of(_summarizer_llm().invoke(prompt))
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


def _tool_outputs(messages):
    """Each tool result as (name, content, None), and after a query result that
    came with a chart, the chart as ("generate_chart", content, its arguments)."""
    for message in messages:
        name = getattr(message, "name", None)
        if not name:
            continue
        yield name, str(getattr(message, "content", "") or ""), None
        chart = chart_of(message) if name == "run_sql_query" else None
        if chart:
            arguments = {"chart_type": chart["chart_type"], "title": chart["title"]}
            yield "generate_chart", f"CHART_JSON:{chart['chartjs_json']}", arguments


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

        def read(block, key, default=""):
            if isinstance(block, dict):
                return block.get(key, default)
            return getattr(block, key, default)

        # A chunk is of one kind, the first block's. A chunk may carry several
        # blocks of that kind; all of their text belongs to the reply.
        kind = "reasoning" if read(token.content_blocks[0], "type") == "reasoning" else "text"
        parts = []
        for block in token.content_blocks:
            block_type = str(read(block, "type") or "text")
            if kind == "reasoning" and block_type == "reasoning":
                parts.append(str(read(block, "reasoning") or ""))
            elif kind == "text" and block_type == "text":
                parts.append(str(read(block, "text") or ""))
        return kind, "".join(parts)

    return "text", llm.text_of(token)


# ── View ───────────────────────────────────────────────────────────


class SqlAgent(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        user_id = str(request.user.id)
        query = request.data.get("query")
        thread_id = request.data.get("thread_id")
        connection_id = request.data.get("connection_id")
        secure_data = request.data.get("secure_data", False)
        # A model that is not enabled falls back to the default chat model.
        try:
            model = llm.resolve_chat_ref(request.data.get("model"))
        except llm.ModelsNotConfigured as e:
            return Response({"error": str(e)}, status=status.HTTP_503_SERVICE_UNAVAILABLE)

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
        config = {"configurable": {"thread_id": thread_id}, "recursion_limit": GRAPH_STEP_LIMIT}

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
            queries_seen: set[str] = set()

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
                                            # A query repeated in this turn is not run again,
                                            # so it is not saved or shown a second time.
                                            repeated = _query_key(sql) in queries_seen
                                            queries_seen.add(_query_key(sql))
                                            if sql and not repeated:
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
                                for name, content, drawn_with_query in _tool_outputs(messages):
                                    if drawn_with_query is not None:
                                        # A chart drawn together with the query: shown to
                                        # the client as the chart tool's own step.
                                        yield _sse(
                                            {
                                                "type": "tool_start",
                                                "name": name,
                                                "args": drawn_with_query,
                                            }
                                        )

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

                                    if name == "run_sql_query" and not content.startswith(
                                        ("ERROR", REPEATED_QUERY)
                                    ):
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

                final_text = llm.text_of(last) if isinstance(last, AIMessage) else ""
                if final_text:
                    produced_response = True
                    yield _sse({"type": "done", "text": final_text})

                # Only title-generate on success — failed runs get cleaned up below.
                if new_thread and produced_response:
                    title_input = f"User: {query}\nAssistant: {final_text}"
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
                            final_text,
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

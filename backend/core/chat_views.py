"""Chat views: listing, renaming, deleting, history, token usage and search."""

from django.db import transaction
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import ChatSession, ConversationMessage, SchemaProject
from .services import llm


def _chat_checkpointer():
    """The checkpointer that stores SQL agent conversations.

    Imported lazily: loading the agent builds its model clients and opens a
    connection pool, which listing or renaming chats must not pay for.
    """
    from core.sql_agent import sql_agent

    return sql_agent.checkpointer


class ChatListView(APIView):
    def get(self, request):
        chats = ChatSession.objects.filter(user=request.user).order_by("-created_at")

        data = [
            {
                "thread_id": c.thread_id,
                "title": c.title,
                "is_starred": c.is_starred,
                "created_at": c.created_at,
            }
            for c in chats
        ]

        return Response(data)


class ChatDetailView(APIView):
    def patch(self, request, thread_id):
        # Accept any subset of {title, is_starred}. At least one must be present.
        title = request.data.get("title")
        is_starred = request.data.get("is_starred")

        if title is None and is_starred is None:
            return Response(
                {"error": "At least one of 'title' or 'is_starred' is required"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            chat = ChatSession.objects.get(thread_id=thread_id, user=request.user)

            if title is not None:
                if not title:
                    return Response(
                        {"error": "Title cannot be empty"}, status=status.HTTP_400_BAD_REQUEST
                    )
                chat.title = title

            if is_starred is not None:
                chat.is_starred = bool(is_starred)

            chat.save()

            return Response(
                {
                    "thread_id": chat.thread_id,
                    "title": chat.title,
                    "is_starred": chat.is_starred,
                }
            )

        except ChatSession.DoesNotExist:
            return Response(
                {"error": "Chat not found or access denied"}, status=status.HTTP_404_NOT_FOUND
            )

    def delete(self, request, thread_id):
        try:
            chat = ChatSession.objects.get(thread_id=thread_id, user=request.user)

            _chat_checkpointer().delete_thread(thread_id)
            chat.delete()
            ConversationMessage.objects.filter(
                user=request.user,
                agent="sql",
                thread_id=thread_id,
            ).delete()

            return Response({"message": "Chat deleted", "thread_id": thread_id})

        except ChatSession.DoesNotExist:
            return Response(
                {"error": "Chat not found or access denied"}, status=status.HTTP_404_NOT_FOUND
            )


class BulkDeleteNonStarredView(APIView):
    """DELETE /api/cleanup/non-starred/ — hard-delete every non-starred chat
    AND every non-starred schema project belonging to the caller. Clears the
    corresponding LangGraph checkpointer threads (chats and schemas use
    independent checkpointers) so message history doesn't linger in the
    checkpointer DB.

    Returns {"count": N} — total items removed (chats + schemas).
    """

    permission_classes = [IsAuthenticated]

    def delete(self, request):
        import logging

        log = logging.getLogger(__name__)

        # Snapshot identifiers before any deletion so we still know what to
        # clean from the checkpointer even if the ORM delete races.
        chat_thread_ids = list(
            ChatSession.objects.filter(user=request.user, is_starred=False).values_list(
                "thread_id", flat=True
            )
        )

        schema_slugs = list(
            SchemaProject.objects.filter(user=request.user, is_starred=False).values_list(
                "slug", flat=True
            )
        )

        # Checkpointer cleanup is best-effort and runs on a separate connection
        # pool — a single failure shouldn't block the rest of the bulk delete.
        chat_checkpointer = _chat_checkpointer()
        for tid in chat_thread_ids:
            try:
                chat_checkpointer.delete_thread(tid)
            except Exception:
                log.exception("Failed to clear chat checkpointer for thread %s", tid)

        # Schema agent has its own checkpointer instance — import lazily to
        # avoid a circular import at module load.
        from core.schema_agent import pg_checkpointer as schema_checkpointer

        for slug in schema_slugs:
            try:
                schema_checkpointer.delete_thread(slug)
            except Exception:
                log.exception("Failed to clear schema checkpointer for slug %s", slug)

        # Atomic: both bulk deletes succeed together or neither does. Keeps the
        # user's sidebar in a consistent state if one query unexpectedly fails.
        with transaction.atomic():
            ChatSession.objects.filter(user=request.user, is_starred=False).delete()
            SchemaProject.objects.filter(user=request.user, is_starred=False).delete()
            # Drop the search-index rows for everything that was removed.
            ConversationMessage.objects.filter(
                user=request.user,
                thread_id__in=chat_thread_ids + schema_slugs,
            ).delete()

        return Response({"count": len(chat_thread_ids) + len(schema_slugs)})


def get_clean_chat_history(raw_messages, reverse=True):
    formatted_history = []

    for message_tuple in raw_messages:
        # Convert list of lists [["content", "..."], ["type", "human"]] to dict
        msg_dict = dict(message_tuple)
        role_type = msg_dict.get("type")

        # We only care about human and ai roles
        if role_type in ["human", "ai"]:
            formatted_history.append(
                {
                    "role": "user" if role_type == "human" else "assistant",
                    "content": llm.text_of(msg_dict.get("content", "")),
                    "id": msg_dict.get("id"),
                    "created_at": msg_dict.get("response_metadata", {}).get(
                        "created_at"
                    ),  # Optional
                }
            )

    if reverse:
        formatted_history.reverse()

    return formatted_history


class ChatHistoryView(APIView):
    def get(self, request, thread_id):
        user = request.user

        # 1. Check the thread exists and belongs to the logged-in user.
        thread_exists = ChatSession.objects.filter(
            thread_id=thread_id,
            user=user,
        ).exists()
        if not thread_exists:
            return Response(
                {"error": "Forbidden: You do not have permission to access this chat state."},
                status=status.HTTP_403_FORBIDDEN,
            )

        try:
            # 2. Pull raw messages from the SQL agent's checkpointer.
            from core.services.chat_history_formatter import format_chat_history
            from core.sql_agent import sql_agent

            config = {"configurable": {"thread_id": thread_id}}
            state = sql_agent.get_state(config)

            if not state or "messages" not in state.values:
                return Response(
                    {"thread_id": thread_id, "messages": []},
                    status=status.HTTP_200_OK,
                )

            raw_messages = state.values.get("messages", [])

            # 3. Format raw LangGraph messages → UI-friendly turns + parts.
            return Response(
                format_chat_history(raw_messages, thread_id=thread_id),
                status=status.HTTP_200_OK,
            )

        except Exception as e:
            return Response({"error": str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


# ── Token Usage ─────────────────────────────────────────────────────


class UsageView(APIView):
    """GET /api/usage/?granularity=hour|day|month|year — token usage for the caller."""

    permission_classes = [IsAuthenticated]

    GRANULARITY_CONFIG = {
        "hour": {"days": 1, "trunc_kind": "hour"},
        "day": {"days": 30, "trunc_kind": "day"},
        "month": {"days": 365, "trunc_kind": "month"},
    }

    QUOTA = 1_000_000  # tokens — TODO: per-user override later

    def get(self, request):
        from datetime import timedelta

        from django.db.models import Sum
        from django.db.models.functions import TruncDate, TruncHour, TruncMonth
        from django.utils import timezone

        from core.models import TokenUsage

        granularity = request.query_params.get("granularity", "day")
        config = self.GRANULARITY_CONFIG.get(granularity)
        if config is None:
            return Response(
                {"error": "granularity must be one of: hour, day, month"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        since = timezone.now() - timedelta(days=config["days"])

        trunc_map = {
            "hour": TruncHour("created_at"),
            "day": TruncDate("created_at"),
            "month": TruncMonth("created_at"),
        }
        trunc = trunc_map[config["trunc_kind"]]

        rows = (
            TokenUsage.objects.filter(user=request.user, created_at__gte=since)
            .annotate(bucket=trunc)
            .values("bucket")
            .annotate(
                input_tokens=Sum("input_tokens"),
                output_tokens=Sum("output_tokens"),
                reasoning_tokens=Sum("reasoning_tokens"),
                total_tokens=Sum("total_tokens"),
            )
            .order_by("bucket")
        )

        all_time = TokenUsage.objects.filter(user=request.user).aggregate(
            total=Sum("total_tokens"),
        )
        total_used = all_time["total"] or 0

        percent_used = round((total_used / self.QUOTA) * 100, 2) if self.QUOTA else 0

        return Response(
            {
                "granularity": granularity,
                "buckets": [
                    {
                        "bucket": r["bucket"].isoformat() if r["bucket"] else None,
                        "input_tokens": r["input_tokens"] or 0,
                        "output_tokens": r["output_tokens"] or 0,
                        "reasoning_tokens": r["reasoning_tokens"] or 0,
                        "total_tokens": r["total_tokens"] or 0,
                    }
                    for r in rows
                ],
                "total_used": total_used,
                "quota": self.QUOTA,
                "percent_used": percent_used,
            }
        )


# ── Chat search ─────────────────────────────────────────────────────


def _search_snippet(text: str, query: str, radius: int = 40) -> str:
    """Return a short window of `text` around the first occurrence of `query`."""
    idx = text.lower().find(query.lower())
    if idx == -1:
        # Full-text matched on a lexeme that isn't a literal substring (stemming,
        # stop-word handling) — fall back to the head of the message.
        head = text[: radius * 2].strip()
        return head + ("…" if len(text) > radius * 2 else "")
    start = max(0, idx - radius)
    end = min(len(text), idx + len(query) + radius)
    return ("…" if start > 0 else "") + text[start:end].strip() + ("…" if end < len(text) else "")


class ChatSearchView(APIView):
    """GET /api/search/?q=... — search the caller's SQL chats and schema
    projects by title and by message content (Postgres full-text).

    Each result identifies a thread:
        {agent: "sql"|"schema", thread_id, title, matched_text|null, rank}
    Title matches carry rank 1.0 so they sort above content matches.
    """

    permission_classes = [IsAuthenticated]

    MIN_QUERY_LEN = 2
    TITLE_LIMIT = 20
    CONTENT_LIMIT = 60

    def get(self, request):
        from django.contrib.postgres.search import SearchQuery, SearchRank
        from django.db.models import Q

        from core.models import ConversationMessage

        query = (request.query_params.get("q") or "").strip()
        if len(query) < self.MIN_QUERY_LEN:
            return Response({"results": []})

        user = request.user
        results = []
        seen = set()  # (agent, thread_id) already represented by a title match

        # ── 1. Title matches (substring, cheap) ───────────────────────
        chats = ChatSession.objects.filter(
            user=user,
            title__icontains=query,
        ).order_by("-created_at")[: self.TITLE_LIMIT]
        for chat in chats:
            seen.add(("sql", chat.thread_id))
            results.append(
                {
                    "agent": "sql",
                    "thread_id": chat.thread_id,
                    "title": chat.title or "Untitled chat",
                    "matched_text": None,
                    "rank": 1.0,
                }
            )

        projects = (
            SchemaProject.objects.filter(user=user)
            .filter(
                Q(name__icontains=query) | Q(description__icontains=query),
            )
            .order_by("-updated_at")[: self.TITLE_LIMIT]
        )
        for project in projects:
            seen.add(("schema", project.slug))
            results.append(
                {
                    "agent": "schema",
                    "thread_id": project.slug,
                    "title": project.name or "Untitled schema",
                    "matched_text": None,
                    "rank": 1.0,
                }
            )

        # ── 2. Message-content matches (full-text, ranked) ────────────
        search_query = SearchQuery(query, config="english")
        hits = (
            ConversationMessage.objects.filter(user=user, search_vector=search_query)
            .annotate(rank=SearchRank("search_vector", search_query))
            .order_by("-rank")[: self.CONTENT_LIMIT]
        )

        # Collapse to the best-ranked message per thread.
        best = {}
        for hit in hits:
            key = (hit.agent, hit.thread_id)
            if key not in seen and key not in best:
                best[key] = hit

        # Resolve titles in bulk; drop hits whose thread was since deleted.
        sql_ids = [tid for (agent, tid) in best if agent == "sql"]
        schema_ids = [tid for (agent, tid) in best if agent == "schema"]
        sql_titles = dict(
            ChatSession.objects.filter(user=user, thread_id__in=sql_ids).values_list(
                "thread_id", "title"
            )
        )
        schema_titles = dict(
            SchemaProject.objects.filter(user=user, slug__in=schema_ids).values_list("slug", "name")
        )

        for (agent, thread_id), hit in best.items():
            if agent == "sql":
                title = sql_titles.get(thread_id)
                fallback = "Untitled chat"
            else:
                title = schema_titles.get(thread_id)
                fallback = "Untitled schema"
            if title is None and thread_id not in (sql_titles if agent == "sql" else schema_titles):
                continue  # thread deleted or not owned — skip orphan index row
            results.append(
                {
                    "agent": agent,
                    "thread_id": thread_id,
                    "title": title or fallback,
                    "matched_text": _search_snippet(hit.text, query),
                    "rank": float(hit.rank),
                }
            )

        results.sort(key=lambda r: r["rank"], reverse=True)
        return Response({"results": results})

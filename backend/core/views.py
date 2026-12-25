from django.contrib.auth import get_user_model, update_session_auth_hash
from django.contrib.auth.tokens import default_token_generator
from django.db import transaction
from django.utils.encoding import force_str
from django.utils.http import urlsafe_base64_decode
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes, throttle_classes
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import SimpleRateThrottle
from rest_framework.views import APIView
from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken, OutstandingToken
from rest_framework_simplejwt.tokens import RefreshToken
from rest_framework_simplejwt.views import TokenObtainPairView

from core.services.email import send_password_reset_email, send_verification_email
from core.services.sample_data import provision_sample_connections

from .models import ChatSession, ConversationMessage, SchemaProject
from .serializers import (
    EmailTokenObtainPairSerializer,
    PasswordChangeSerializer,
    PasswordResetConfirmSerializer,
    PasswordResetRequestSerializer,
    PasswordResetValidateSerializer,
    SignupSerializer,
    UpdateUserProfileSerializer,
)

User = get_user_model()

# from rest_framework.throttling import UserRateThrottle


class EmailTokenObtainPairView(TokenObtainPairView):
    serializer_class = EmailTokenObtainPairSerializer
    permission_classes = [AllowAny]


class FivePerMinuteThrottle(SimpleRateThrottle):
    scope = "signup"

    def get_cache_key(self, request, view):
        # throttle by IP address
        return self.get_ident(request)


class PasswordResetThrottle(SimpleRateThrottle):
    scope = "password_reset"

    def get_cache_key(self, request, view):
        return self.get_ident(request)


@api_view(["POST"])
@permission_classes([AllowAny])
@throttle_classes([FivePerMinuteThrottle])
def signup(request):
    serializer = SignupSerializer(data=request.data)
    if serializer.is_valid():
        user = serializer.save()

        # Seed read-only sample DBs (Netflix etc.) so the user can try the
        # agent immediately without connecting their own database. Wrapped in
        # try/except — signup must never fail because provisioning hiccuped.
        try:
            provision_sample_connections(user)
        except Exception:
            import logging

            logging.getLogger(__name__).exception(
                "Failed to provision sample connections for user %s",
                user.pk,
            )

        try:
            send_verification_email(user)
        except Exception:
            return Response(
                {
                    "message": "Account created successfully, but we could not send the verification email right now. Please use the resend verification option."
                },
                status=status.HTTP_201_CREATED,
            )

        return Response(
            {"message": "Account created. Please check your email to verify."},
            status=status.HTTP_201_CREATED,
        )

    return Response(
        {
            "success": False,
            "message": "Signup failed",
            "errors": serializer.errors,
        },
        status=status.HTTP_400_BAD_REQUEST,
    )


@api_view(["POST"])
@throttle_classes([FivePerMinuteThrottle])
def logout(request):
    try:
        refresh_token = request.data.get("refresh")
        token = RefreshToken(refresh_token)
        token.blacklist()
        return Response({"message": "Logged out successfully"})
    except Exception:
        return Response({"error": "Invalid refresh token"}, status=status.HTTP_400_BAD_REQUEST)


@api_view(["POST"])
@permission_classes([AllowAny])
@throttle_classes([FivePerMinuteThrottle])
def email_verify(request):
    """Verify an account using a uid/token pair.

    Email verification is intentionally **decoupled from session creation**:
    the user may click the verification link on a different device from the
    one they signed up on, and auto-issuing tokens here would log them in
    where they weren't expecting it (and leave the signup device hanging).
    The caller (frontend) shows a "verified — please log in" state and the
    user logs in explicitly on the device they want to use.
    """
    uid = request.data.get("uid")
    token = request.data.get("token")

    if not uid or not token:
        return Response(
            {"success": False, "message": "UID and Token are required."},
            status=status.HTTP_400_BAD_REQUEST,
        )

    try:
        uid_decoded = force_str(urlsafe_base64_decode(uid))
        user = User.objects.get(pk=uid_decoded)
    except (TypeError, ValueError, OverflowError, User.DoesNotExist):
        return Response(
            {"success": False, "message": "Invalid user ID."},
            status=status.HTTP_400_BAD_REQUEST,
        )

    if not default_token_generator.check_token(user, token):
        return Response(
            {"success": False, "message": "Invalid or expired token."},
            status=status.HTTP_400_BAD_REQUEST,
        )

    # Idempotent: clicking the link twice still returns success on the second click.
    if not user.email_verified:
        user.is_active = True
        user.email_verified = True
        user.save()

    return Response(
        {
            "success": True,
            "message": "Email verified successfully. You can now log in.",
        }
    )


@api_view(["POST"])
@permission_classes([AllowAny])
@throttle_classes([FivePerMinuteThrottle])
def resend_verification(request):
    """Resend verification email if account exists and is unverified."""
    email = request.data.get("email", "").lower()
    try:
        user = User.objects.get(email=email)
    except User.DoesNotExist:
        user = None

    if user and not getattr(user, "email_verified", False):
        try:
            send_verification_email(user)
        except Exception:
            # Generic response anyway — don't reveal send failures to callers.
            pass
    return Response(
        {
            "message": "If the account exists and is not verified, a verification email has been sent."
        }
    )


@api_view(["GET"])
def current_user(request):
    user = request.user
    return Response(
        {
            "id": user.id,
            "email": user.email,
            "first_name": user.first_name,
            "last_name": user.last_name,
            # "username": user.username,
        }
    )


@api_view(["PUT"])
def update_user_profile(request):
    """
    Update the currently authenticated user's first name and last name.
    Required fields: first_name, last_name
    """
    serializer = UpdateUserProfileSerializer(request.user, data=request.data, partial=True)
    if serializer.is_valid():
        serializer.save()
        return Response(
            {
                "user": {
                    "id": request.user.id,
                    "email": request.user.email,
                    "first_name": request.user.first_name,
                    "last_name": request.user.last_name,
                    # 'username': request.user.username
                },
                "message": "Profile updated successfully",
            },
            status=status.HTTP_200_OK,
        )
    return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)


# ===== PASSWORD RESET ENDPOINTS =====


@api_view(["POST"])
@permission_classes([AllowAny])
@throttle_classes([PasswordResetThrottle])
def password_reset(request):
    """
    Forgot password endpoint.
    Sends password reset link to user's email.
    Always returns generic response to prevent user enumeration.
    """
    serializer = PasswordResetRequestSerializer(data=request.data)
    if serializer.is_valid():
        email = serializer.validated_data["email"]
        try:
            user = User.objects.get(email=email)
            send_password_reset_email(user)
        except User.DoesNotExist:
            # Generic response - don't reveal if email exists
            pass
        except Exception:
            # Don't leak send failures either.
            pass

    return Response(
        {"message": "If the account exists, a password reset link has been sent."},
        status=status.HTTP_200_OK,
    )


@api_view(["POST"])
@permission_classes([AllowAny])
@throttle_classes([PasswordResetThrottle])
def password_reset_validate(request):
    """
    Validate password reset token before showing reset form.
    Frontend calls this to check if token is valid.
    """
    serializer = PasswordResetValidateSerializer(data=request.data)
    if serializer.is_valid():
        uid = serializer.validated_data["uid"]
        token = serializer.validated_data["token"]

        try:
            uid_decoded = force_str(urlsafe_base64_decode(uid))
            user = User.objects.get(pk=uid_decoded)
        except (TypeError, ValueError, OverflowError, User.DoesNotExist):
            return Response(
                {"valid": False, "message": "Invalid or expired token."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # Check token validity
        if default_token_generator.check_token(user, token):
            return Response({"valid": True}, status=status.HTTP_200_OK)
        else:
            return Response(
                {"valid": False, "message": "Invalid or expired token."},
                status=status.HTTP_400_BAD_REQUEST,
            )

    return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)


@api_view(["POST"])
@permission_classes([AllowAny])
@throttle_classes([PasswordResetThrottle])
def password_reset_confirm(request):
    """
    Reset password with new password.
    Requires valid uid and token. Re-validates token for security.
    """
    serializer = PasswordResetConfirmSerializer(data=request.data)
    if serializer.is_valid():
        uid = serializer.validated_data["uid"]
        token = serializer.validated_data["token"]
        password = serializer.validated_data["password1"]

        try:
            uid_decoded = force_str(urlsafe_base64_decode(uid))
            user = User.objects.get(pk=uid_decoded)
        except (TypeError, ValueError, OverflowError, User.DoesNotExist):
            return Response(
                {"message": "Invalid or expired token."}, status=status.HTTP_400_BAD_REQUEST
            )

        # Re-validate token (security measure)
        if not default_token_generator.check_token(user, token):
            return Response(
                {"message": "Invalid or expired token."}, status=status.HTTP_400_BAD_REQUEST
            )

        # Atomic: the password change and the invalidation of existing refresh
        # tokens must succeed together. Partial state (new password set but old
        # tokens still valid) is a security issue.
        with transaction.atomic():
            user.set_password(password)
            user.save()

            for token in OutstandingToken.objects.filter(user=user):
                BlacklistedToken.objects.get_or_create(token=token)

        return Response({"message": "Password reset successful."}, status=status.HTTP_200_OK)

    return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)


@api_view(["POST"])
@permission_classes([IsAuthenticated])  # Requires authentication
@throttle_classes([PasswordResetThrottle])
def password_change(request):
    """
    Authenticated user password change endpoint.
    User must provide old password and new password.
    """
    user = request.user

    serializer = PasswordChangeSerializer(data=request.data)
    if serializer.is_valid():
        old_password = serializer.validated_data["old_password"]
        new_password = serializer.validated_data["new_password1"]

        # Check old password matches
        if not user.check_password(old_password):
            return Response(
                {"old_password": ["Old password is incorrect."]}, status=status.HTTP_400_BAD_REQUEST
            )

        # Set new password
        user.set_password(new_password)
        user.save()

        # Keep user logged in after password change
        update_session_auth_hash(request, user)

        return Response({"message": "Password changed successfully."}, status=status.HTTP_200_OK)

    return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)


# def password_change(request):
#     user = request.user

#     serializer = PasswordChangeSerializer(data=request.data)
#     if serializer.is_valid():
#         old_password = serializer.validated_data['old_password']
#         new_password = serializer.validated_data['new_password1']

#         if not user.check_password(old_password):
#             return Response(
#                 {"old_password": ["Old password is incorrect."]},
#                 status=status.HTTP_400_BAD_REQUEST
#             )

#         user.set_password(new_password)
#         user.save()

#         # Invalidate all existing refresh tokens
#         from rest_framework_simplejwt.token_blacklist.models import OutstandingToken, BlacklistedToken
#         for token in OutstandingToken.objects.filter(user=user):
#             BlacklistedToken.objects.get_or_create(token=token)

#         return Response(
#             {"message": "Password changed successfully. Please log in again."},
#             status=status.HTTP_200_OK
#         )

#     return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)


def _chat_checkpointer():
    """The checkpointer that stores SQL agent conversations.

    Imported lazily: loading the agent builds its model clients and opens a
    connection pool, which the auth views in this module must not pay for.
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
                    "content": msg_dict.get("content", ""),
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

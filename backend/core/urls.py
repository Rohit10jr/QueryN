from django.urls import path
from rest_framework_simplejwt.views import TokenRefreshView, TokenVerifyView

from . import auth_views, chat_views, memory_views, model_views
from .connection_views import (
    ConnectionDetailView,
    ConnectionListView,
    ConnectionRefreshView,
    ConnectView,
    FileConnectView,
    RestoreSampleConnectionsView,
)
from .health_views import healthz
from .run_views import RunCancelView
from .schema_agent import SchemaAgent
from .schema_agent_hybrid import SchemaAgentHybrid
from .schema_views import (
    GetSQLVariantView,
    SchemaProjectDetailView,
    SchemaProjectListView,
)
from .sql_agent import SqlAgent
from .sql_views import (
    ChartRefreshView,
    ExportCSVView,
    RunSQLView,
    SQLResultUpdateView,
    ThreadResultsView,
)

urlpatterns = [
    # JWT auth
    path("token/", auth_views.EmailTokenObtainPairView.as_view(), name="token_obtain_pair"),
    path("token/refresh/", TokenRefreshView.as_view(), name="token_refresh"),
    path("token/verify/", TokenVerifyView.as_view(), name="token_verify"),
    # User
    path("signup/", auth_views.signup, name="signup"),
    path("email/verify/", auth_views.email_verify, name="email_verify"),
    path("email/verify/resend/", auth_views.resend_verification, name="resend_verification"),
    path("logout/", auth_views.logout, name="logout"),
    path("whoami/", auth_views.current_user, name="current_user"),
    path("update-profile/", auth_views.update_user_profile, name="update_profile"),
    # Password reset (forgot password)
    path("password/reset/", auth_views.password_reset, name="password_reset"),
    path(
        "password/reset/validate/",
        auth_views.password_reset_validate,
        name="password_reset_validate",
    ),
    path(
        "password/reset/confirm/", auth_views.password_reset_confirm, name="password_reset_confirm"
    ),
    # Password change (authenticated)
    path("password/change/", auth_views.password_change, name="password_change"),
    # generic chat session
    path("threads/<str:thread_id>/history/", chat_views.ChatHistoryView.as_view()),
    path("threads/", chat_views.ChatListView.as_view()),
    path("threads/<str:thread_id>/", chat_views.ChatDetailView.as_view()),
    # path("threads/<str:thread_id>/delete/", chat_views.ChatDeleteView.as_view()),
    # Bulk cleanup — removes every non-starred chat AND non-starred schema
    # project for the caller. Lives outside /threads/ now because it spans
    # both resources.
    path("cleanup/non-starred/", chat_views.BulkDeleteNonStarredView.as_view()),
    # Connections
    path("connect/", ConnectView.as_view(), name="connect"),
    path("connect/file/", FileConnectView.as_view(), name="connect_file"),
    path("connections/", ConnectionListView.as_view(), name="connections"),
    path(
        "connections/restore-samples/",
        RestoreSampleConnectionsView.as_view(),
        name="connections_restore_samples",
    ),
    path(
        "connection/<uuid:connection_id>/", ConnectionDetailView.as_view(), name="connection_detail"
    ),
    path(
        "connection/<uuid:connection_id>/refresh/",
        ConnectionRefreshView.as_view(),
        name="connection_refresh",
    ),
    # Token usage
    path("usage/", chat_views.UsageView.as_view(), name="usage"),
    path("models/", model_views.ModelListView.as_view(), name="models"),
    path("admin/models/", model_views.AdminModelsView.as_view(), name="admin_models"),
    path(
        "admin/models/providers/",
        model_views.AdminProviderListView.as_view(),
        name="admin_model_providers",
    ),
    path(
        "admin/models/providers/<str:provider>/",
        model_views.AdminProviderDetailView.as_view(),
        name="admin_model_provider",
    ),
    path(
        "admin/models/providers/<str:provider>/refresh/",
        model_views.AdminProviderRefreshView.as_view(),
        name="admin_model_provider_refresh",
    ),
    path(
        "admin/models/settings/",
        model_views.AdminModelSettingsView.as_view(),
        name="admin_model_settings",
    ),
    path(
        "admin/models/embedding/",
        model_views.AdminEmbeddingView.as_view(),
        name="admin_model_embedding",
    ),
    path(
        "admin/models/embedding/models/",
        model_views.AdminEmbeddingModelsView.as_view(),
        name="admin_model_embedding_models",
    ),
    # Chat search (full-text across SQL chats + schema projects)
    path("search/", chat_views.ChatSearchView.as_view(), name="chat_search"),
    # Long-term memory (user-facing CRUD over what the agents remember)
    path("memories/", memory_views.MemoryListCreateView.as_view(), name="memories"),
    path(
        "memories/<str:memory_id>/", memory_views.MemoryDetailView.as_view(), name="memory_detail"
    ),
    # SQL agent
    path("sql-agent/", SqlAgent.as_view(), name="sql_agent"),
    # Saved results of a SQL chat (queries, run results, charts)
    path(
        "conversation/<str:thread_id>/results/", ThreadResultsView.as_view(), name="thread_results"
    ),
    path("conversation/<str:thread_id>/run-sql/", RunSQLView.as_view(), name="run_sql"),
    # SCHEMA Agent
    # path("variants/", GetSQLVariantView.as_view(), name="ai-project-variants"),
    # Two designs of the schema agent. Both take the same request and send the
    # same events, so a client can use either without changes. Continue a
    # project with the design that started it: the two keep different state.
    #
    # Hybrid (the one the client uses): a router picks a fixed pipeline. The
    # number of model calls per request is fixed, which keeps a request inside
    # per-minute token limits.
    path("schema-agent/", SchemaAgentHybrid.as_view(), name="schema_view"),
    # Agentic: one model decides when to call the schema, SQL and validation
    # tools, and loops until done. More flexible, but uses more tokens and the
    # request length is not bounded. Kept available for comparison and for
    # providers with higher limits.
    path("schema-agent/agentic/", SchemaAgent.as_view(), name="schema_view_agentic"),
    path("schema-projects/", SchemaProjectListView.as_view(), name="ai-project-list"),
    path(
        "schema-project/<slug:slug>/", SchemaProjectDetailView.as_view(), name="ai-project-detail"
    ),
    path("schema-variants/", GetSQLVariantView.as_view(), name="ai-project-variants"),
    # Results
    path("result/sql/<uuid:result_id>/", SQLResultUpdateView.as_view(), name="result_sql_update"),
    path(
        "result/chart/<uuid:result_id>/refresh/", ChartRefreshView.as_view(), name="chart_refresh"
    ),
    path("result/<uuid:result_id>/export-csv/", ExportCSVView.as_view(), name="export_csv"),
    # Cancel an in-flight schema/SQL agent run
    path("runs/<str:run_id>/cancel/", RunCancelView.as_view(), name="run_cancel"),
    # Liveness + DB readiness probe (no auth)
    path("healthz/", healthz, name="healthz"),
]

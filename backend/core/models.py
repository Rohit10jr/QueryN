import json
import logging
import uuid

from django.conf import settings
from django.contrib.auth.models import AbstractBaseUser, BaseUserManager, PermissionsMixin
from django.contrib.postgres.indexes import GinIndex
from django.contrib.postgres.search import SearchVectorField
from django.db import models, transaction
from django.utils import timezone

from .fields import EncryptedDSNField, EncryptedTextField, dsn_fingerprint
from .utils import generate_project_title

logger = logging.getLogger(__name__)


class CustomUserManager(BaseUserManager):
    def create_user(self, email, password=None, **extra_fields):
        if not email:
            raise ValueError("Email must be provided")

        email = self.normalize_email(email)
        user = self.model(email=email, **extra_fields)
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_superuser(self, email, password=None, **extra_fields):
        extra_fields.setdefault("is_staff", True)
        extra_fields.setdefault("is_superuser", True)

        if extra_fields.get("is_staff") is not True:
            raise ValueError("Superuser must have is_staff=True")
        if extra_fields.get("is_superuser") is not True:
            raise ValueError("Superuser must have is_superuser=True")

        return self.create_user(email, password, **extra_fields)


class CustomUser(AbstractBaseUser, PermissionsMixin):
    email = models.EmailField(unique=True)

    first_name = models.CharField(max_length=150)
    last_name = models.CharField(max_length=150)

    is_active = models.BooleanField(default=True)
    is_staff = models.BooleanField(default=False)

    date_joined = models.DateTimeField(default=timezone.now)

    email_verified = models.BooleanField(default=False)

    # user_type = models.CharField(max_length=20, choices=USER_TYPES, default="Job_Seeker")
    # last_login = models.DateTimeField(auto_now=True)
    # is_verified = models.BooleanField(default=False)

    objects = CustomUserManager()

    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = ["first_name", "last_name"]

    def __str__(self):
        return f"{self.id} - {self.email}"

    @property
    def full_name(self):
        return f"{self.first_name} {self.last_name}".strip()


DEFAULT_PROJECT_NAME = "New Project"
DEFAULT_DESCRIPTION = "Ai generated SQl and Schema"


class Connection(models.Model):
    """Stores a database connection that the user wants to query via the SQL agent."""

    class ConnectionType(models.TextChoices):
        POSTGRES = "postgres", "PostgreSQL"
        MYSQL = "mysql", "MySQL"
        MSSQL = "mssql", "Microsoft SQL Server"
        SQLITE = "sqlite", "SQLite"
        CSV = "csv", "CSV"
        EXCEL = "excel", "Excel"
        SAS = "sas", "SAS"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="connections",
    )
    # Stored encrypted; reads as the plain DSN. See core/fields.py.
    dsn = EncryptedDSNField()
    # Fingerprint of the DSN, set on save. Used wherever DSNs are compared.
    dsn_hash = models.CharField(max_length=64, editable=False)
    database = models.CharField(max_length=255)
    name = models.CharField(max_length=255)
    type = models.CharField(max_length=20, choices=ConnectionType.choices)
    dialect = models.CharField(max_length=50, blank=True, null=True)
    is_sample = models.BooleanField(default=False)
    options = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ("user", "dsn_hash")
        ordering = ["-created_at"]

    def save(self, *args, **kwargs):
        self.dsn_hash = dsn_fingerprint(self.dsn)
        if kwargs.get("update_fields") is not None and "dsn" in kwargs["update_fields"]:
            kwargs["update_fields"] = {*kwargs["update_fields"], "dsn_hash"}
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.name} ({self.type})"


class ChatSession(models.Model):
    thread_id = models.CharField(max_length=50, unique=True, blank=True)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="ai_projects",
    )
    connection = models.ForeignKey(
        Connection,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="conversations",
    )
    title = models.CharField(
        max_length=255,
        default=DEFAULT_PROJECT_NAME,
        null=True,
        blank=True,
    )
    is_starred = models.BooleanField(default=False, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.title} ({self.thread_id})"


class Result(models.Model):
    """Stores structured LLM outputs (SQL queries, run results, charts) linked to a conversation."""

    class ResultType(models.TextChoices):
        SQL_QUERY_STRING = "SQL_QUERY_STRING", "SQL Query String"
        SQL_QUERY_RUN_RESULT = "SQL_QUERY_RUN_RESULT", "SQL Query Run Result"
        CHART_GENERATION_RESULT = "CHART_GENERATION_RESULT", "Chart Generation Result"
        SELECTED_TABLES = "SELECTED_TABLES", "Selected Tables"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    thread_id = models.CharField(max_length=50, db_index=True)
    content = models.TextField()
    type = models.CharField(max_length=30, choices=ResultType.choices)
    linked_id = models.UUIDField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at"]

    def __str__(self):
        return f"{self.type} ({self.id})"


class TokenUsage(models.Model):
    """Append-only ledger of LLM token usage. One row per LLM round-trip.

    Written by the agent stream loop (sql_agent.SqlAgent.stream_generator) when
    each AIMessage update arrives carrying `usage_metadata`.
    """

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="token_usage",
    )
    thread_id = models.CharField(max_length=50, db_index=True, blank=True)
    model_name = models.CharField(max_length=128)
    provider = models.CharField(max_length=32, default="groq")

    input_tokens = models.IntegerField(default=0)
    output_tokens = models.IntegerField(default=0)
    reasoning_tokens = models.IntegerField(default=0)
    total_tokens = models.IntegerField(default=0)

    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["user", "created_at"]),
        ]

    def __str__(self) -> str:
        return f"{self.user_id} · {self.model_name} · {self.total_tokens}t"


class ConversationMessage(models.Model):
    """Denormalized, searchable copy of conversation text.

    The real messages live in the LangGraph checkpointer blobs, which the Django
    ORM cannot query. After each agent turn we mirror the human/assistant text
    into this table so chat search can run Postgres full-text queries against it.
    One row per message; the rows for a thread are rebuilt wholesale on each turn
    (see core.services.search_index.reindex_thread).
    """

    class Agent(models.TextChoices):
        SQL = "sql", "SQL agent"
        SCHEMA = "schema", "Schema agent"

    class Role(models.TextChoices):
        USER = "user", "User"
        ASSISTANT = "assistant", "Assistant"

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="conversation_messages",
    )
    agent = models.CharField(max_length=10, choices=Agent.choices)
    # ChatSession.thread_id for the SQL agent, SchemaProject.slug for the schema agent.
    thread_id = models.CharField(max_length=64, db_index=True)
    role = models.CharField(max_length=10, choices=Role.choices)
    text = models.TextField()
    search_vector = SearchVectorField(null=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["id"]
        indexes = [
            GinIndex(fields=["search_vector"]),
            models.Index(fields=["user", "agent", "thread_id"]),
        ]

    def __str__(self) -> str:
        return f"{self.agent}:{self.thread_id} [{self.role}]"


DEFAULT_DESCRIPTION = "Ai generated SQl and Schema"


class SchemaProject(models.Model):
    """
    Stores AI-generated SQL schema projects.
    JSON is treated as the source of truth.
    """

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="schema_projects",
    )
    name = models.CharField(
        max_length=255,
        default=DEFAULT_PROJECT_NAME,
        null=True,
        blank=True,
    )
    description = models.CharField(
        max_length=255,
        default=DEFAULT_DESCRIPTION,
        null=True,
        blank=True,
    )
    slug = models.SlugField(max_length=100, unique=True, blank=True)
    complete_json = models.JSONField(null=True, blank=True)
    schema_json = models.JSONField(null=True, blank=True)
    sql_json = models.JSONField(null=True, blank=True)
    seed_json = models.JSONField(null=True, blank=True)
    variants = models.JSONField(default=dict, blank=True)
    is_starred = models.BooleanField(default=False, db_index=True)
    # True when the user has hand-edited sql_json / seed_json since the last
    # agent regeneration. UI uses this to show a "manually edited" badge on
    # the Tables / ER diagram views (which are derived from schema_json and
    # may have diverged from the edited SQL).
    sql_edited_manually = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def save_variant(self, dialect, sql_table, sql_seed):
        """Helper to save a variant into the nested JSON structure"""
        if not self.variants:
            self.variants = {}

        self.variants[dialect] = {"sql_table": sql_table, "sql_seed_data": sql_seed}
        # Only update the 'variants' column for performance
        self.save(update_fields=["variants"])

    def save(self, *args, **kwargs):
        if not self.slug:
            # slug: userId-uuid
            self.slug = f"{self.user_id}-{uuid.uuid4().hex[:12]}"

        if self.schema_json and (not self.name or self.name == DEFAULT_PROJECT_NAME):
            try:
                schema_text = json.dumps(json.loads(self.schema_json), indent=2)
            except ValueError:
                schema_text = None
                logger.exception("Schema project has invalid schema JSON; title not generated")

            title = generate_project_title(schema_text) if schema_text else None
            if title:
                self.name, self.description = title

        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.name} ({self.slug})"


class ModelProvider(models.Model):
    """A model provider the admin has set up, with the models it offers.

    `available_models` is the list fetched from the provider (or typed by the admin):
    `[{"id", "name", "context_window", "max_output_tokens", "enabled"}]`.
    Only entries with `enabled` true can be used.
    """

    # The name LangChain knows the provider by, e.g. "groq" (core/services/llm.py).
    provider = models.CharField(max_length=40, unique=True)
    # Empty when the key comes from the provider's environment variable.
    api_key = EncryptedTextField(blank=True, default="")
    available_models = models.JSONField(default=list, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return self.provider

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)
        _forget_model_settings()

    def delete(self, *args, **kwargs):
        result = super().delete(*args, **kwargs)
        _forget_model_settings()
        return result


class ModelSettings(models.Model):
    """The installation's default models. There is one row.

    Each value is a model reference, `<provider>:<model id>`, or empty.
    An empty background model means "use the chat model".
    """

    SINGLETON_PK = 1

    class BackgroundMode(models.TextChoices):
        SINGLE = "single", "One model for every background job"
        PER_JOB = "per_job", "A model for each background job"

    # What a new chat starts on, and what a request without a model runs on.
    chat_model = models.CharField(max_length=200, blank=True, default="")
    background_mode = models.CharField(
        max_length=10, choices=BackgroundMode.choices, default=BackgroundMode.SINGLE
    )
    background_model = models.CharField(max_length=200, blank=True, default="")
    title_model = models.CharField(max_length=200, blank=True, default="")
    summary_model = models.CharField(max_length=200, blank=True, default="")
    memory_model = models.CharField(max_length=200, blank=True, default="")

    # The embedding model behind long-term memory. With no provider chosen,
    # memory is off.
    embedding_provider = models.CharField(max_length=40, blank=True, default="")
    embedding_model = models.CharField(max_length=200, blank=True, default="")
    # True: use the key saved for this provider's chat models.
    embedding_same_key = models.BooleanField(default=True)
    embedding_api_key = EncryptedTextField(blank=True, default="")
    # Whether the provider has to be asked for the vector size memory stores.
    embedding_pin_dims = models.BooleanField(default=False)
    # The model the stored memories were embedded with. Vectors of two models
    # cannot be compared, so another model is refused while memories exist.
    memory_embedding = models.CharField(max_length=250, blank=True, default="")
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name_plural = "model settings"

    def __str__(self):
        return "Model settings"

    @classmethod
    def load(cls) -> "ModelSettings":
        row, _created = cls.objects.get_or_create(pk=cls.SINGLETON_PK)
        return row

    def background_ref(self, job: str) -> str:
        """The model chosen for a background job, or "" when none is."""
        if self.background_mode == self.BackgroundMode.PER_JOB:
            return getattr(self, f"{job}_model", "") or ""
        return self.background_model or ""

    def save(self, *args, **kwargs):
        self.pk = self.SINGLETON_PK
        super().save(*args, **kwargs)
        _forget_model_settings()


def _forget_model_settings() -> None:
    """Drop what core.services.llm has cached about the model settings.

    Cleared now, so this thread sees its own change, and again once the
    change is committed: between the two, another thread could read the old
    rows back into the cache.
    """
    # Imported here: core.services.llm reads these models.
    from core.services.llm import clear_cache

    clear_cache()
    transaction.on_commit(clear_cache)

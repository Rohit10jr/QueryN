"""Which chat models the installation uses, and how they are built.

Nothing in the backend names a model. An admin sets up providers (Groq,
OpenAI, ...), enables the models users may pick, and chooses the defaults;
all of it is stored in `ModelProvider` and `ModelSettings`. This module reads
that and hands the rest of the backend ready-to-use chat models.

A model is referred to by a "ref": `<provider>:<model id>`, for example
`groq:some-vendor/some-model`. The provider part is the name LangChain's
`init_chat_model` knows the provider by.

The API key of a provider is the one saved for it, or else the provider's
environment variable.

    resolve_chat_ref(requested)   the ref to use for a user's request
    chat_model(ref, **params)     a chat model for that ref
    background_model(job, ...)    the model for titles, summaries or memory
    enabled_models()              what the model picker lists
"""

from __future__ import annotations

import hashlib
import importlib.util
import logging
import os
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from langchain.chat_models import init_chat_model

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ProviderSpec:
    """A provider the backend can talk to once its package is installed."""

    slug: str  # the name init_chat_model knows it by
    label: str
    package: str
    env_vars: tuple[str, ...]


PROVIDERS: dict[str, ProviderSpec] = {
    spec.slug: spec
    for spec in (
        ProviderSpec("groq", "Groq", "langchain_groq", ("GROQ_API_KEY",)),
        ProviderSpec("openai", "OpenAI", "langchain_openai", ("OPENAI_API_KEY",)),
        ProviderSpec("anthropic", "Anthropic", "langchain_anthropic", ("ANTHROPIC_API_KEY",)),
        ProviderSpec(
            "google_genai",
            "Google Gemini",
            "langchain_google_genai",
            ("GEMINI_API_KEY", "GOOGLE_API_KEY"),
        ),
        ProviderSpec("mistralai", "Mistral", "langchain_mistralai", ("MISTRAL_API_KEY",)),
        ProviderSpec("deepseek", "DeepSeek", "langchain_deepseek", ("DEEPSEEK_API_KEY",)),
        ProviderSpec("xai", "xAI", "langchain_xai", ("XAI_API_KEY",)),
    )
}

# Jobs the user does not pick a model for.
BACKGROUND_JOBS = ("title", "summary", "memory")

NOT_CONFIGURED = "No model is set up yet. An admin needs to enable one in Settings, under Models."


class ModelsNotConfigured(Exception):
    """No usable chat model: nothing is enabled, or its provider has no key."""

    def __init__(self, message: str = NOT_CONFIGURED):
        super().__init__(message)


# ── Refs ────────────────────────────────────────────────────────────


def make_ref(provider: str, model: str) -> str:
    return f"{provider}:{model}"


def split_ref(ref: str) -> tuple[str, str]:
    """`groq:vendor/model` -> (`groq`, `vendor/model`)."""
    provider, separator, model = (ref or "").partition(":")
    if not separator or not provider or not model:
        raise ValueError(f"Not a model reference: {ref!r}")
    return provider, model


# ── Providers ───────────────────────────────────────────────────────


def installed_providers() -> dict[str, ProviderSpec]:
    """The providers whose LangChain package is installed."""
    return {
        slug: spec
        for slug, spec in PROVIDERS.items()
        if importlib.util.find_spec(spec.package) is not None
    }


def env_api_key(provider: str) -> str:
    spec = PROVIDERS.get(provider)
    if spec is None:
        return ""
    for name in spec.env_vars:
        value = os.getenv(name)
        if value:
            return value
    return ""


# ── What the admin has set up (read from the database, briefly cached) ──


@dataclass(frozen=True)
class EmbeddingConfig:
    provider: str
    model: str
    api_key: str = field(repr=False)
    pin_dims: bool = False


@dataclass(frozen=True)
class _Snapshot:
    # provider -> saved key ("" when it comes from the environment). Kept out
    # of repr so a logged snapshot never shows a key.
    api_keys: dict[str, str] = field(repr=False)
    models: tuple[dict, ...]  # enabled models, in the admin's order
    chat_ref: str
    background: dict[str, str]  # job -> ref ("" when none is chosen)
    embedding: EmbeddingConfig | None = field(default=None, repr=False)


_SNAPSHOT_SECONDS = 30
_lock = threading.Lock()
_snapshot: _Snapshot | None = None
_snapshot_at = 0.0
# Raised by clear_cache. A read that started before a clear belongs to an
# older generation and is not kept, so it cannot put stale settings back.
_generation = 0
_built: dict[tuple, Any] = {}


def clear_cache() -> None:
    """Forget what was read and built. Called whenever the settings change."""
    global _snapshot, _generation
    with _lock:
        _snapshot = None
        _generation += 1
        _built.clear()


def _read_snapshot() -> _Snapshot:
    from core.models import ModelProvider, ModelSettings

    api_keys: dict[str, str] = {}
    models: list[dict] = []
    for row in ModelProvider.objects.order_by("created_at", "pk"):
        spec = PROVIDERS.get(row.provider)
        api_keys[row.provider] = row.api_key or ""
        for entry in row.available_models or []:
            if not entry.get("enabled") or not entry.get("id"):
                continue
            models.append(
                {
                    "id": make_ref(row.provider, entry["id"]),
                    "provider": row.provider,
                    "provider_label": spec.label if spec else row.provider,
                    "model": entry["id"],
                    "name": entry.get("name") or entry["id"],
                    "context_window": entry.get("context_window"),
                    "max_output_tokens": entry.get("max_output_tokens"),
                }
            )

    settings_row = ModelSettings.objects.filter(pk=ModelSettings.SINGLETON_PK).first()
    chat_ref = settings_row.chat_model if settings_row else ""
    background = {job: "" for job in BACKGROUND_JOBS}
    if settings_row:
        for job in BACKGROUND_JOBS:
            background[job] = settings_row.background_ref(job)
    return _Snapshot(
        api_keys, tuple(models), chat_ref, background, _embedding_of(settings_row, api_keys)
    )


def _embedding_of(row, api_keys: dict[str, str]) -> EmbeddingConfig | None:
    """The embedding model the admin chose, if it has a key to run with."""
    if row is None or not row.embedding_provider or not row.embedding_model:
        return None
    provider = row.embedding_provider
    if provider not in installed_providers():
        return None
    if row.embedding_same_key:
        api_key = api_keys.get(provider) or env_api_key(provider)
    else:
        api_key = row.embedding_api_key
    if not api_key:
        return None
    return EmbeddingConfig(provider, row.embedding_model, api_key, row.embedding_pin_dims)


def _current() -> _Snapshot:
    global _snapshot, _snapshot_at
    with _lock:
        if _snapshot is not None and time.monotonic() - _snapshot_at < _SNAPSHOT_SECONDS:
            return _snapshot
        generation = _generation
    fresh = _read_snapshot()
    with _lock:
        if generation == _generation:
            _snapshot, _snapshot_at = fresh, time.monotonic()
    return fresh


def embedding_config() -> EmbeddingConfig | None:
    """The embedding model behind memory, or None when memory is off."""
    return _current().embedding


def provider_api_key(provider: str) -> str:
    """The key saved for a provider, or else the one in its environment variable."""
    return _current().api_keys.get(provider) or env_api_key(provider)


def _usable(snapshot: _Snapshot) -> list[dict]:
    installed = installed_providers()
    return [
        model
        for model in snapshot.models
        if model["provider"] in installed
        and (snapshot.api_keys.get(model["provider"]) or env_api_key(model["provider"]))
    ]


def enabled_models() -> list[dict]:
    """The models users may pick: enabled, installed, and with a key to call them."""
    return [dict(model) for model in _usable(_current())]


def default_chat_ref() -> str | None:
    """The model a chat starts on: the admin's choice, else the first enabled one."""
    snapshot = _current()
    usable = _usable(snapshot)
    refs = [model["id"] for model in usable]
    if snapshot.chat_ref in refs:
        return snapshot.chat_ref
    return refs[0] if refs else None


def resolve_chat_ref(requested: str | None) -> str:
    """The ref to run a request on.

    `requested` is what the client sent: a ref, or a bare model id from a
    client that predates refs. Anything that is not enabled falls back to the
    default chat model.
    """
    usable = _usable(_current())
    if requested:
        for model in usable:
            if requested in (model["id"], model["model"]):
                return model["id"]
    default = default_chat_ref()
    if default is None:
        raise ModelsNotConfigured()
    return default


def background_ref(job: str) -> str:
    """The ref for a background job: the admin's choice, else the default chat model."""
    if job not in BACKGROUND_JOBS:
        raise ValueError(f"Unknown background job: {job!r}")
    snapshot = _current()
    chosen = snapshot.background.get(job) or ""
    if chosen and chosen in [model["id"] for model in _usable(snapshot)]:
        return chosen
    default = default_chat_ref()
    if default is None:
        raise ModelsNotConfigured()
    return default


# ── Reading a reply ─────────────────────────────────────────────────


def text_of(message_or_content) -> str:
    """The plain text of a model's reply.

    Some providers return the reply as a string, others as a list of blocks
    (text next to tool calls or reasoning). Only the text blocks are kept.
    Accepts a message or its `content`.
    """
    content = getattr(message_or_content, "content", message_or_content)
    if content is None:
        return ""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for block in content:
            if isinstance(block, str):
                parts.append(block)
            elif isinstance(block, dict) and block.get("type", "text") == "text":
                parts.append(str(block.get("text") or ""))
        return "".join(parts)
    return str(content)


# ── Building models ─────────────────────────────────────────────────


def build_chat_model(provider: str, model: str, api_key: str, **params):
    """A new chat model. Raises ModelsNotConfigured when it cannot be built."""
    spec = installed_providers().get(provider)
    if spec is None:
        raise ModelsNotConfigured(f"The model provider '{provider}' is not available.")
    if not api_key:
        raise ModelsNotConfigured(f"No API key is set for {spec.label}.")
    return init_chat_model(model, model_provider=provider, api_key=api_key, **params)


def chat_model(
    ref: str,
    *,
    variant: str = "",
    derive: Callable[[Any], Any] | None = None,
    **params,
):
    """The chat model for a ref, built once and reused.

    `params` go to the model (`temperature`, `max_tokens`, `timeout`,
    `max_retries`, `disable_streaming`). To reuse something made from the
    model, such as the model with tools bound, pass `derive` and a `variant`
    name that identifies it.
    """
    provider, model = split_ref(ref)
    api_key = provider_api_key(provider)
    # A fingerprint of the key, not the key: a new key builds a new model, and
    # the key itself is not kept in the cache's keys.
    key_fingerprint = hashlib.sha256(api_key.encode()).hexdigest()
    cache_key = (ref, key_fingerprint, variant, tuple(sorted(params.items())))
    with _lock:
        cached = _built.get(cache_key)
    if cached is not None:
        return cached

    built = build_chat_model(provider, model, api_key, **params)
    if derive is not None:
        built = derive(built)
    with _lock:
        _built[cache_key] = built
    return built


def background_model(
    job: str, *, variant: str = "", derive: Callable[[Any], Any] | None = None, **params
):
    """The chat model for titles, summaries or memory."""
    return chat_model(background_ref(job), variant=f"{job}:{variant}", derive=derive, **params)

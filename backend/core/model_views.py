"""Model routes.

`GET /api/models/` is for every signed-in user: it lists the chat models an
admin has enabled and names the default one. The model picker is built from it.

Everything under `/api/admin/models/` is for admins only (the staff user
created at deployment). There an admin adds a provider and its API key,
enables the models users may pick, and chooses the defaults:

    GET    admin/models/                         everything, for the settings page
    POST   admin/models/providers/               add a provider (checks the key)
    PATCH  admin/models/providers/<provider>/    change the key, enable models, add or remove one
    POST   admin/models/providers/<provider>/refresh/   fetch the model list again
    DELETE admin/models/providers/<provider>/    remove a provider
    PUT    admin/models/settings/                the default chat and background models

An API key is never returned: responses carry a short preview of it.
"""

import logging
import sys

from django.db import IntegrityError, transaction
from rest_framework import status
from rest_framework.permissions import IsAdminUser, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from core.models import ModelProvider, ModelSettings
from core.services import embeddings, llm, memory, model_listing
from core.services.model_listing import ModelListError


class ModelListView(APIView):
    """The chat models a user may pick, and the one a new chat starts on.

    Response: `{"models": [{"id", "model", "name", "provider",
    "provider_label", "context_window", "max_output_tokens"}], "default": id}`.
    `id` is what the agent routes accept as `model`. With nothing set up the
    list is empty and `default` is null.
    """

    permission_classes = [IsAuthenticated]

    def get(self, request):
        return Response({"models": llm.enabled_models(), "default": llm.default_chat_ref()})


# ── Admin ───────────────────────────────────────────────────────────

logger = logging.getLogger(__name__)

MAX_MODEL_ID_LENGTH = 120
SETTINGS_FIELDS = ("chat_model", "background_model", "title_model", "summary_model", "memory_model")


def key_preview(api_key: str) -> str:
    """Enough of a key to recognise it, and no more."""
    if not api_key:
        return ""
    return "…" + api_key[-4:] if len(api_key) >= 12 else "…"


def _provider_payload(row: ModelProvider) -> dict:
    spec = llm.PROVIDERS.get(row.provider)
    env_key = llm.env_api_key(row.provider)
    if row.api_key:
        key_source, preview = "saved", key_preview(row.api_key)
    elif env_key:
        key_source, preview = "environment", key_preview(env_key)
    else:
        key_source, preview = "none", ""
    return {
        "provider": row.provider,
        "label": spec.label if spec else row.provider,
        "installed": row.provider in llm.installed_providers(),
        "can_list_models": model_listing.can_list(row.provider),
        "key_source": key_source,
        "key_preview": preview,
        "models": [
            {
                "id": entry["id"],
                "name": entry.get("name") or entry["id"],
                "context_window": entry.get("context_window"),
                "max_output_tokens": entry.get("max_output_tokens"),
                "enabled": bool(entry.get("enabled")),
                "custom": bool(entry.get("custom")),
                "unlisted": bool(entry.get("unlisted")),
            }
            for entry in row.available_models or []
            if entry.get("id")
        ],
    }


def _settings_payload() -> dict:
    row = ModelSettings.objects.filter(pk=ModelSettings.SINGLETON_PK).first() or ModelSettings()
    payload = {field: getattr(row, field) for field in SETTINGS_FIELDS}
    payload["background_mode"] = row.background_mode
    return payload


def _state() -> dict:
    """Everything the admin's Models page shows."""
    rows = {row.provider: row for row in ModelProvider.objects.order_by("created_at", "pk")}
    return {
        "available_providers": [
            {
                "provider": slug,
                "label": spec.label,
                "added": slug in rows,
                "key_in_environment": bool(llm.env_api_key(slug)),
                "can_list_models": model_listing.can_list(slug),
            }
            for slug, spec in llm.installed_providers().items()
        ],
        "providers": [_provider_payload(row) for row in rows.values()],
        "settings": _settings_payload(),
        "enabled_models": llm.enabled_models(),
        "default_model": llm.default_chat_ref(),
        "embedding": _embedding_payload(rows),
    }


def _embedding_payload(rows: dict) -> dict:
    """The embedding model behind memory, and what could be chosen instead."""
    row = ModelSettings.objects.filter(pk=ModelSettings.SINGLETON_PK).first() or ModelSettings()
    provider = row.embedding_provider
    if not provider:
        key_source, preview = "none", ""
    elif row.embedding_same_key:
        saved = rows[provider].api_key if provider in rows else ""
        env_key = llm.env_api_key(provider)
        if saved:
            key_source, preview = "provider", key_preview(saved)
        elif env_key:
            key_source, preview = "environment", key_preview(env_key)
        else:
            key_source, preview = "none", ""
    elif row.embedding_api_key:
        key_source, preview = "own", key_preview(row.embedding_api_key)
    else:
        key_source, preview = "none", ""
    return {
        "provider": provider,
        "model": row.embedding_model,
        "same_key": row.embedding_same_key,
        "key_source": key_source,
        "key_preview": preview,
        # Chosen and has a key: memory is on.
        "enabled": memory.is_enabled(),
        "dimensions": embeddings.EMBEDDING_DIMS,
        # While memories exist only the model they were made with can be used.
        "locked_to": row.memory_embedding if _memories_exist() else "",
        "providers": [
            {
                "provider": slug,
                "label": spec.label,
                # A key the "same key" box could use.
                "has_provider_key": bool(
                    (rows[slug].api_key if slug in rows else "") or llm.env_api_key(slug)
                ),
            }
            for slug, spec in embeddings.providers().items()
        ],
    }


def _memories_exist() -> bool:
    """For display. When it cannot be known, the model is shown as locked."""
    try:
        return memory.has_memories()
    except Exception:
        logger.warning("Could not look for stored memories (%s)", type(sys.exc_info()[1]).__name__)
        return True


def _locked_out(row, ref: str) -> Response | None:
    """A refusal if `ref` is not the model the stored memories were made with."""
    if not row.memory_embedding or row.memory_embedding == ref:
        return None
    try:
        exist = memory.has_memories()
    except Exception as e:
        # Not knowing is not "there are none": the change is refused.
        logger.warning("Could not look for stored memories (%s)", type(e).__name__)
        return _error(
            "The memory store could not be read, so the model cannot be changed right now.",
            status.HTTP_503_SERVICE_UNAVAILABLE,
        )
    if not exist:
        return None
    return _error(
        "Memories were stored with another embedding model "
        f"({row.memory_embedding}), and a different model cannot read them. "
        "Changing the model while memories exist is not supported yet.",
        status.HTTP_409_CONFLICT,
    )


def _error(message: str, code: int = status.HTTP_400_BAD_REQUEST) -> Response:
    return Response({"error": message}, status=code)


def _merge_listed(listed: list[dict], existing: list[dict]) -> list[dict]:
    """The provider's current list, keeping what the admin enabled or typed.

    A model the admin typed by hand stays even if the provider does not list
    it. A listed model that has disappeared is dropped, unless it is enabled:
    then it stays, marked `unlisted`, because people may be using it.
    """
    before = {entry["id"]: entry for entry in existing or [] if entry.get("id")}
    merged = [
        {**entry, "enabled": bool(before.get(entry["id"], {}).get("enabled"))} for entry in listed
    ]
    listed_ids = {entry["id"] for entry in listed}
    for entry in before.values():
        if entry["id"] in listed_ids:
            continue
        if entry.get("custom"):
            merged.append(entry)
        elif entry.get("enabled"):
            # Still in use: kept, and marked so the admin can see it and decide.
            merged.append({**entry, "unlisted": True})
    return merged


def _fetch_models(provider: str, api_key: str) -> list[dict]:
    """The provider's models, which also proves the key works.

    A provider whose models cannot be listed gives an empty list: its key
    cannot be checked here and the admin types the model ids.
    """
    if not model_listing.can_list(provider):
        return []
    return model_listing.list_models(provider, api_key)


def _clean_model_id(value) -> str | None:
    if not isinstance(value, str):
        return None
    value = value.strip()
    if not value or len(value) > MAX_MODEL_ID_LENGTH or any(c.isspace() for c in value):
        return None
    return value


def _drop_unusable_defaults() -> None:
    """Clear a default that points at a model which is no longer enabled."""
    usable = {model["id"] for model in llm.enabled_models()}
    row = ModelSettings.objects.filter(pk=ModelSettings.SINGLETON_PK).first()
    if row is None:
        return
    changed = False
    for field in SETTINGS_FIELDS:
        if getattr(row, field) and getattr(row, field) not in usable:
            setattr(row, field, "")
            changed = True
    if changed:
        row.save(update_fields=[*SETTINGS_FIELDS, "updated_at"])


class AdminModelsView(APIView):
    """Everything the admin's Models page shows. See the module docstring."""

    permission_classes = [IsAdminUser]

    def get(self, request):
        return Response(_state())


def _body(request) -> dict | None:
    """The JSON body, if it is an object."""
    return request.data if isinstance(request.data, dict) else None


def _key_from(data: dict) -> str | None:
    """The `api_key` of a body as text; None when it is not text."""
    value = data.get("api_key", "")
    if value is None:
        return ""
    return value.strip() if isinstance(value, str) else None


def _id_list(data: dict, field: str) -> list[str] | None:
    """A list of model ids from the body; None when it is anything else."""
    ids = data.get(field)
    if not isinstance(ids, list) or not all(isinstance(i, str) for i in ids):
        return None
    return ids


NOT_AN_OBJECT = "Send a JSON object."
KEY_NOT_TEXT = "api_key must be text."


class AdminProviderListView(APIView):
    """Add a provider.

    Body: `{"provider": "groq", "api_key": "..."}`. Leave `api_key` out to use
    the key in the provider's environment variable. The key is checked by
    asking the provider for its models; a key the provider rejects is not
    saved. The provider is added with its models listed and none enabled.
    """

    permission_classes = [IsAdminUser]

    def post(self, request):
        data = _body(request)
        if data is None:
            return _error(NOT_AN_OBJECT)
        provider = data.get("provider")
        api_key = _key_from(data)
        if api_key is None:
            return _error(KEY_NOT_TEXT)
        if not isinstance(provider, str) or provider not in llm.installed_providers():
            return _error("Unknown provider.")
        already = _error("This provider has already been added.", status.HTTP_409_CONFLICT)
        if ModelProvider.objects.filter(provider=provider).exists():
            return already
        effective_key = api_key or llm.env_api_key(provider)
        if not effective_key:
            return _error("Enter an API key for this provider.")
        try:
            listed = _fetch_models(provider, effective_key)
        except ModelListError as e:
            return _error(str(e))

        try:
            with transaction.atomic():
                ModelProvider.objects.create(
                    provider=provider,
                    api_key=api_key,
                    available_models=_merge_listed(listed, []),
                )
        except IntegrityError:
            # Added by someone else while the key was being checked.
            return already
        return Response(_state(), status=status.HTTP_201_CREATED)


class AdminProviderDetailView(APIView):
    """Change or remove one provider.

    PATCH body, every part optional:
    - `api_key`: a new key (checked first). An empty string removes the saved
      key, so the one in the environment is used.
    - `enabled_models`: the ids users may pick; every other model is disabled.
    - `add_models`: ids to add by hand, for a model the provider does not list.
      They are added enabled; an id that is already there is enabled.
    - `remove_models`: ids of hand-added models to remove.
    """

    permission_classes = [IsAdminUser]

    def patch(self, request, provider):
        data = _body(request)
        if data is None:
            return _error(NOT_AN_OBJECT)
        missing = _error("This provider has not been added.", status.HTTP_404_NOT_FOUND)
        if not ModelProvider.objects.filter(provider=provider).exists():
            return missing

        # Everything is checked before anything is asked of the provider.
        lists: dict[str, list[str]] = {}
        for field in ("add_models", "remove_models", "enabled_models"):
            if field in data:
                ids = _id_list(data, field)
                if ids is None:
                    return _error(f"{field} must be a list of model ids.")
                lists[field] = ids
        to_add = [_clean_model_id(raw) for raw in lists.get("add_models", [])]
        if None in to_add:
            return _error("A model id must be a short text without spaces.")

        new_key = None
        listed = None
        if "api_key" in data:
            new_key = _key_from(data)
            if new_key is None:
                return _error(KEY_NOT_TEXT)
            effective_key = new_key or llm.env_api_key(provider)
            if not effective_key:
                return _error("Without a saved key this provider has no key at all.")
            try:
                # The slow call to the provider, made outside any transaction.
                listed = _fetch_models(provider, effective_key)
            except ModelListError as e:
                return _error(str(e))

        # The row is read again and locked, so a change made by someone else
        # while the provider was being asked is not overwritten.
        with transaction.atomic():
            row = ModelProvider.objects.select_for_update().filter(provider=provider).first()
            if row is None:
                return missing
            models = [dict(entry) for entry in row.available_models or []]
            if new_key is not None:
                row.api_key = new_key
                if model_listing.can_list(provider):
                    models = _merge_listed(listed, models)

            by_id = {entry["id"]: entry for entry in models}
            added: set[str] = set()
            for model_id in to_add:
                if model_id in by_id:
                    by_id[model_id]["enabled"] = True
                else:
                    entry = {"id": model_id, "name": model_id, "enabled": True, "custom": True}
                    models.append(entry)
                    by_id[model_id] = entry
                added.add(model_id)

            if "remove_models" in lists:
                gone = set(lists["remove_models"])
                models = [e for e in models if not (e.get("custom") and e["id"] in gone)]

            if "enabled_models" in lists:
                wanted = set(lists["enabled_models"])
                unknown = sorted(wanted - {entry["id"] for entry in models})
                if unknown:
                    return _error(f"Not a model of this provider: {', '.join(unknown)}")
                for entry in models:
                    # A model added in this same request stays enabled.
                    entry["enabled"] = entry["id"] in wanted or entry["id"] in added

            row.available_models = models
            row.save(update_fields=["api_key", "available_models", "updated_at"])
            _drop_unusable_defaults()
        return Response(_state())

    def delete(self, request, provider):
        row = ModelProvider.objects.filter(provider=provider).first()
        if row is None:
            return _error("This provider has not been added.", status.HTTP_404_NOT_FOUND)
        with transaction.atomic():
            row.delete()
            _drop_unusable_defaults()
        return Response(_state())


class AdminProviderRefreshView(APIView):
    """Fetch a provider's model list again, keeping what is enabled."""

    permission_classes = [IsAdminUser]

    def post(self, request, provider):
        missing = _error("This provider has not been added.", status.HTTP_404_NOT_FOUND)
        if not ModelProvider.objects.filter(provider=provider).exists():
            return missing
        if not model_listing.can_list(provider):
            return _error("This provider's models cannot be listed; add them by id.")
        try:
            listed = model_listing.list_models(provider, llm.provider_api_key(provider))
        except ModelListError as e:
            return _error(str(e))
        with transaction.atomic():
            row = ModelProvider.objects.select_for_update().filter(provider=provider).first()
            if row is None:
                return missing
            row.available_models = _merge_listed(listed, row.available_models)
            row.save(update_fields=["available_models", "updated_at"])
            _drop_unusable_defaults()
        return Response(_state())


class AdminModelSettingsView(APIView):
    """Set the default models.

    Body, every part optional: `chat_model`, `background_mode` (`single` or
    `per_job`), `background_model`, `title_model`, `summary_model`,
    `memory_model`. Each model is a reference from `enabled_models`, or an
    empty string for "none chosen". With no background model chosen,
    background jobs use the chat model.
    """

    permission_classes = [IsAdminUser]

    def put(self, request):
        data = request.data
        usable = {model["id"] for model in llm.enabled_models()}
        row = ModelSettings.load()

        for field in SETTINGS_FIELDS:
            if field not in data:
                continue
            value = data.get(field) or ""
            if not isinstance(value, str):
                return _error(f"{field} must be a model reference.")
            if value and value not in usable:
                return _error(f"{field}: this model is not enabled.")
            setattr(row, field, value)

        if "background_mode" in data:
            mode = data.get("background_mode")
            if mode not in ModelSettings.BackgroundMode.values:
                return _error("background_mode must be 'single' or 'per_job'.")
            row.background_mode = mode

        # Only these fields: the embedding choice is saved by its own route.
        row.save(update_fields=[*SETTINGS_FIELDS, "background_mode", "updated_at"])
        return Response(_state())


def _embedding_key(data: dict, row, provider: str, same_key: bool) -> str | None:
    """The key an embedding request would run with; None when `api_key` is not text."""
    if same_key:
        return llm.provider_api_key(provider)
    typed = _key_from(data)
    if typed is None:
        return None
    if typed:
        return typed
    # No new key typed: the saved one, if it was saved for this provider.
    return row.embedding_api_key if row.embedding_provider == provider else ""


NO_EMBEDDING_KEY = "There is no API key for this provider. Enter one, or add the provider above."


class AdminEmbeddingModelsView(APIView):
    """The embedding models a provider offers, for the admin to choose from.

    POST body: `{"provider": "openai", "same_key": true}` or
    `{"provider": "openai", "same_key": false, "api_key": "..."}`. It is a POST
    because a key may be sent. Answers `{"models": [{"id", "name"}]}`.
    """

    permission_classes = [IsAdminUser]

    def post(self, request):
        data = _body(request)
        if data is None:
            return _error(NOT_AN_OBJECT)
        provider = data.get("provider")
        if not isinstance(provider, str) or provider not in embeddings.providers():
            return _error("This provider has no embedding models.")
        row = ModelSettings.objects.filter(pk=ModelSettings.SINGLETON_PK).first() or ModelSettings()
        api_key = _embedding_key(data, row, provider, data.get("same_key") is not False)
        if api_key is None:
            return _error(KEY_NOT_TEXT)
        if not api_key:
            return _error(NO_EMBEDDING_KEY)
        try:
            listed = model_listing.list_embedding_models(provider, api_key)
        except ModelListError as e:
            return _error(str(e))
        return Response({"models": [{"id": m["id"], "name": m["name"]} for m in listed]})


class AdminEmbeddingView(APIView):
    """Choose the embedding model behind long-term memory, or turn memory off.

    PUT body: `{"provider", "model", "same_key", "api_key"}`.
    - An empty `provider` turns memory off. Stored memories are kept.
    - `same_key` true uses the key of that provider's chat models (saved or
      from the environment). False uses `api_key`; leave it out to keep the
      one already saved.
    - The model is tried before it is saved: it has to answer, and its vectors
      have to be of the size memory stores. Otherwise nothing is saved and the
      reason is returned.
    - While memories exist, only the model they were made with can be chosen:
      vectors of two models cannot be compared.
    """

    permission_classes = [IsAdminUser]

    def put(self, request):
        data = _body(request)
        if data is None:
            return _error(NOT_AN_OBJECT)
        provider = data.get("provider")
        if not isinstance(provider, str):
            # An empty text turns memory off; a missing provider is a mistake.
            return _error("provider must be text; send an empty text to turn memory off.")

        if not provider:
            with transaction.atomic():
                row = ModelSettings.objects.select_for_update().get(pk=ModelSettings.load().pk)
                row.embedding_provider = ""
                row.embedding_model = ""
                row.embedding_api_key = ""
                row.embedding_same_key = True
                row.save()
            return Response(_state())

        if provider not in embeddings.providers():
            return _error("This provider has no embedding models.")
        model = _clean_model_id(data.get("model"))
        if model is None:
            return _error("Choose an embedding model.")
        same_key = data.get("same_key") is not False
        row = ModelSettings.load()
        api_key = _embedding_key(data, row, provider, same_key)
        if api_key is None:
            return _error(KEY_NOT_TEXT)
        if not api_key:
            return _error(NO_EMBEDDING_KEY)

        ref = llm.make_ref(provider, model)
        refusal = _locked_out(row, ref)
        if refusal is not None:
            return refusal

        try:
            # The slow call to the provider, made outside any transaction.
            pin_dims = embeddings.check(provider, model, api_key)
        except embeddings.EmbeddingCheckError as e:
            return _error(str(e))

        with transaction.atomic():
            row = ModelSettings.objects.select_for_update().get(pk=row.pk)
            # Looked at again: a memory may have been stored while the
            # provider was being asked.
            refusal = _locked_out(row, ref)
            if refusal is not None:
                return refusal
            row.embedding_provider = provider
            row.embedding_model = model
            row.embedding_same_key = same_key
            row.embedding_api_key = "" if same_key else api_key
            row.embedding_pin_dims = pin_dims
            row.memory_embedding = ref
            row.save()
        return Response(_state())

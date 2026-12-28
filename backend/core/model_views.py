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

from django.db import transaction
from rest_framework import status
from rest_framework.permissions import IsAdminUser, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from core.models import ModelProvider, ModelSettings
from core.services import llm, model_listing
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

MAX_MODEL_ID_LENGTH = 120
SETTINGS_FIELDS = ("chat_model", "background_model", "title_model", "summary_model", "memory_model")


def key_preview(api_key: str) -> str:
    """Enough of a key to recognise it, and no more."""
    if not api_key:
        return ""
    if len(api_key) < 12:
        return "…" + api_key[-2:]
    return f"{api_key[:4]}…{api_key[-4:]}"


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
    }


def _error(message: str, code: int = status.HTTP_400_BAD_REQUEST) -> Response:
    return Response({"error": message}, status=code)


def _merge_listed(listed: list[dict], existing: list[dict]) -> list[dict]:
    """The provider's current list, keeping what the admin enabled or typed.

    A model the admin typed by hand stays even if the provider does not list
    it. A listed model that has disappeared is dropped.
    """
    before = {entry["id"]: entry for entry in existing or [] if entry.get("id")}
    merged = [
        {**entry, "enabled": bool(before.get(entry["id"], {}).get("enabled"))} for entry in listed
    ]
    listed_ids = {entry["id"] for entry in listed}
    merged += [
        entry for entry in before.values() if entry.get("custom") and entry["id"] not in listed_ids
    ]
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
        row.save()


class AdminModelsView(APIView):
    """Everything the admin's Models page shows. See the module docstring."""

    permission_classes = [IsAdminUser]

    def get(self, request):
        return Response(_state())


class AdminProviderListView(APIView):
    """Add a provider.

    Body: `{"provider": "groq", "api_key": "..."}`. Leave `api_key` out to use
    the key in the provider's environment variable. The key is checked by
    asking the provider for its models; a key the provider rejects is not
    saved. The provider is added with its models listed and none enabled.
    """

    permission_classes = [IsAdminUser]

    def post(self, request):
        provider = request.data.get("provider")
        api_key = (request.data.get("api_key") or "").strip()
        if provider not in llm.installed_providers():
            return _error("Unknown provider.")
        if ModelProvider.objects.filter(provider=provider).exists():
            return _error("This provider has already been added.", status.HTTP_409_CONFLICT)
        effective_key = api_key or llm.env_api_key(provider)
        if not effective_key:
            return _error("Enter an API key for this provider.")
        try:
            listed = _fetch_models(provider, effective_key)
        except ModelListError as e:
            return _error(str(e))

        ModelProvider.objects.create(
            provider=provider,
            api_key=api_key,
            available_models=_merge_listed(listed, []),
        )
        return Response(_state(), status=status.HTTP_201_CREATED)


class AdminProviderDetailView(APIView):
    """Change or remove one provider.

    PATCH body, every part optional:
    - `api_key`: a new key (checked first). An empty string removes the saved
      key, so the one in the environment is used.
    - `enabled_models`: the ids users may pick; every other model is disabled.
    - `add_models`: ids to add by hand, for a model the provider does not list.
      They are added enabled.
    - `remove_models`: ids of hand-added models to remove.
    """

    permission_classes = [IsAdminUser]

    def patch(self, request, provider):
        row = ModelProvider.objects.filter(provider=provider).first()
        if row is None:
            return _error("This provider has not been added.", status.HTTP_404_NOT_FOUND)
        data = request.data

        if "api_key" in data:
            api_key = (data.get("api_key") or "").strip()
            effective_key = api_key or llm.env_api_key(provider)
            if not effective_key:
                return _error("Without a saved key this provider has no key at all.")
            try:
                listed = _fetch_models(provider, effective_key)
            except ModelListError as e:
                return _error(str(e))
            row.api_key = api_key
            if model_listing.can_list(provider):
                row.available_models = _merge_listed(listed, row.available_models)

        models = [dict(entry) for entry in row.available_models or []]
        added: set[str] = set()

        if "add_models" in data:
            ids = data.get("add_models")
            if not isinstance(ids, list):
                return _error("add_models must be a list of model ids.")
            known = {entry["id"] for entry in models}
            for raw in ids:
                model_id = _clean_model_id(raw)
                if model_id is None:
                    return _error("A model id must be a short text without spaces.")
                if model_id not in known:
                    models.append(
                        {"id": model_id, "name": model_id, "enabled": True, "custom": True}
                    )
                    known.add(model_id)
                    added.add(model_id)

        if "remove_models" in data:
            ids = data.get("remove_models")
            if not isinstance(ids, list):
                return _error("remove_models must be a list of model ids.")
            models = [entry for entry in models if not (entry.get("custom") and entry["id"] in ids)]

        if "enabled_models" in data:
            ids = data.get("enabled_models")
            if not isinstance(ids, list):
                return _error("enabled_models must be a list of model ids.")
            unknown = sorted(set(map(str, ids)) - {entry["id"] for entry in models})
            if unknown:
                return _error(f"Not a model of this provider: {', '.join(unknown)}")
            for entry in models:
                # A model added in this same request stays enabled.
                entry["enabled"] = entry["id"] in ids or entry["id"] in added

        with transaction.atomic():
            row.available_models = models
            row.save()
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
        row = ModelProvider.objects.filter(provider=provider).first()
        if row is None:
            return _error("This provider has not been added.", status.HTTP_404_NOT_FOUND)
        if not model_listing.can_list(provider):
            return _error("This provider's models cannot be listed; add them by id.")
        try:
            listed = model_listing.list_models(provider, llm.provider_api_key(provider))
        except ModelListError as e:
            return _error(str(e))
        with transaction.atomic():
            row.available_models = _merge_listed(listed, row.available_models)
            row.save()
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

        row.save()
        return Response(_state())

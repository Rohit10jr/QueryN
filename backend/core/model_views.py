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

from django.db import IntegrityError, transaction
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
    }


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
        row.save()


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

        row.save()
        return Response(_state())

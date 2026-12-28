"""Asking a provider which models an API key offers.

LangChain builds a model for any provider but cannot list a key's models, so
each provider's own "list models" call is made here. The same call proves the
key works: it is how a key is checked before it is saved.

`list_models(provider, api_key)` returns chat models as
`[{"id", "name", "context_window", "max_output_tokens"}]`. A limit the
provider does not report is None. `list_embedding_models` does the same for
embedding models, for the providers that have them.

A provider with no lister here can still be used: the admin types the model
id by hand.
"""

from __future__ import annotations

import logging
from collections.abc import Callable

import httpx

logger = logging.getLogger(__name__)

TIMEOUT_SECONDS = 20


class ModelListError(Exception):
    """The provider could not be asked, or refused the key.

    `invalid_key` is True when the provider answered that the key is wrong,
    as opposed to being unreachable or failing.
    """

    def __init__(self, message: str, *, invalid_key: bool = False):
        super().__init__(message)
        self.invalid_key = invalid_key


def _get(url: str, *, headers: dict, params: dict | None = None) -> dict:
    """GET a provider's model list. Never puts the key in an error message."""
    try:
        response = httpx.get(url, headers=headers, params=params, timeout=TIMEOUT_SECONDS)
    except httpx.HTTPError as e:
        raise ModelListError(
            f"The provider could not be reached ({type(e).__name__}). Try again."
        ) from None
    if response.status_code == 401 or _says_key_is_invalid(response):
        raise ModelListError("The provider rejected this API key.", invalid_key=True)
    if response.status_code == 403:
        # A real key can be refused too: a restricted key, a region, or an
        # API that is not switched on for the account.
        raise ModelListError(
            "The provider did not allow this key to list its models (403). "
            "Check the key's permissions with the provider."
        )
    if response.status_code >= 400:
        raise ModelListError(f"The provider answered with an error ({response.status_code}).")
    try:
        return response.json()
    except ValueError:
        raise ModelListError("The provider's answer could not be read.") from None


def _says_key_is_invalid(response) -> bool:
    """Google answers 400, not 401, for a wrong key and says so in the body."""
    if response.status_code != 400:
        return False
    body = response.text or ""
    return "API_KEY_INVALID" in body or "API key not valid" in body


def _entry(model_id, name=None, context_window=None, max_output_tokens=None) -> dict:
    return {
        "id": model_id,
        "name": name or model_id,
        "context_window": context_window if isinstance(context_window, int) else None,
        "max_output_tokens": max_output_tokens if isinstance(max_output_tokens, int) else None,
    }


def _bearer(api_key: str) -> dict:
    return {"Authorization": f"Bearer {api_key}"}


# ── OpenAI-style lists (`{"data": [{"id": ...}]}`) ──────────────────

# Words in a model id that mark a model as not for chat. These providers list
# speech, image, moderation and embedding models next to the chat ones and
# only some say which is which.
_NOT_CHAT = (
    "whisper",
    "tts",
    "audio",
    "transcribe",
    "embed",
    "moderation",
    "guard",
    "dall-e",
    "image",
    "realtime",
    "sora",
    "orpheus",
    "video",
    "instruct",
    "babbage",
    "davinci",
)


def _looks_like_chat(model_id: str) -> bool:
    lowered = model_id.lower()
    return not any(word in lowered for word in _NOT_CHAT)


def _openai_style(url: str) -> Callable[[str], list[dict]]:
    def lister(api_key: str) -> list[dict]:
        rows = _get(url, headers=_bearer(api_key)).get("data") or []
        return [_entry(row["id"]) for row in rows if row.get("id") and _looks_like_chat(row["id"])]

    return lister


def _groq(api_key: str) -> list[dict]:
    rows = _get("https://api.groq.com/openai/v1/models", headers=_bearer(api_key)).get("data") or []
    models = []
    for row in rows:
        model_id = row.get("id")
        if not model_id or row.get("active") is False:
            continue
        outputs = row.get("output_modalities")
        if outputs is not None and "text" not in outputs:
            continue
        if not _looks_like_chat(model_id):
            continue
        models.append(
            _entry(model_id, None, row.get("context_window"), row.get("max_completion_tokens"))
        )
    return models


def _anthropic(api_key: str) -> list[dict]:
    payload = _get(
        "https://api.anthropic.com/v1/models",
        headers={"x-api-key": api_key, "anthropic-version": "2023-06-01"},
        params={"limit": 1000},
    )
    return [
        _entry(
            row["id"],
            row.get("display_name"),
            row.get("max_input_tokens"),
            row.get("max_tokens"),
        )
        for row in payload.get("data") or []
        if row.get("id")
    ]


def _google_rows(api_key: str) -> list[dict]:
    payload = _get(
        "https://generativelanguage.googleapis.com/v1beta/models",
        headers={"x-goog-api-key": api_key},
        params={"pageSize": 1000},
    )
    return payload.get("models") or []


def _google_id(row: dict) -> str:
    return (row.get("name") or "").removeprefix("models/")


def _google(api_key: str) -> list[dict]:
    return [
        _entry(
            _google_id(row),
            row.get("displayName"),
            row.get("inputTokenLimit"),
            row.get("outputTokenLimit"),
        )
        for row in _google_rows(api_key)
        if _google_id(row)
        and "generateContent" in (row.get("supportedGenerationMethods") or [])
        and _looks_like_chat(_google_id(row))
    ]


def _google_embeddings(api_key: str) -> list[dict]:
    return [
        _entry(_google_id(row), row.get("displayName"), row.get("inputTokenLimit"))
        for row in _google_rows(api_key)
        if _google_id(row) and "embedContent" in (row.get("supportedGenerationMethods") or [])
    ]


def _mistral(api_key: str) -> list[dict]:
    rows = _get("https://api.mistral.ai/v1/models", headers=_bearer(api_key)).get("data") or []
    models = []
    for row in rows:
        capabilities = row.get("capabilities") or {}
        if not row.get("id") or capabilities.get("completion_chat") is False:
            continue
        if not _looks_like_chat(row["id"]):
            continue
        models.append(_entry(row["id"], row.get("name"), row.get("max_context_length")))
    return models


def _openai_embeddings(api_key: str) -> list[dict]:
    rows = _get("https://api.openai.com/v1/models", headers=_bearer(api_key)).get("data") or []
    return [_entry(row["id"]) for row in rows if "embedding" in (row.get("id") or "")]


def _mistral_embeddings(api_key: str) -> list[dict]:
    rows = _get("https://api.mistral.ai/v1/models", headers=_bearer(api_key)).get("data") or []
    return [_entry(row["id"]) for row in rows if "embed" in (row.get("id") or "")]


CHAT_LISTERS: dict[str, Callable[[str], list[dict]]] = {
    "groq": _groq,
    "openai": _openai_style("https://api.openai.com/v1/models"),
    "anthropic": _anthropic,
    "google_genai": _google,
    "mistralai": _mistral,
    "deepseek": _openai_style("https://api.deepseek.com/models"),
    "xai": _openai_style("https://api.x.ai/v1/models"),
}

EMBEDDING_LISTERS: dict[str, Callable[[str], list[dict]]] = {
    "google_genai": _google_embeddings,
    "openai": _openai_embeddings,
    "mistralai": _mistral_embeddings,
}


def can_list(provider: str) -> bool:
    return provider in CHAT_LISTERS


def _run(lister: Callable[[str], list[dict]], api_key: str) -> list[dict]:
    if not api_key:
        raise ModelListError("No API key was given.", invalid_key=True)
    if not api_key.isascii() or not api_key.isprintable():
        # Such a key cannot be sent in a header; a pasted smart quote does this.
        raise ModelListError(
            "This API key contains characters a key cannot have. Paste it again.",
            invalid_key=True,
        )
    return _listed(lister, api_key)


def _listed(lister: Callable[[str], list[dict]], api_key: str) -> list[dict]:
    try:
        models = lister(api_key)
    except ModelListError:
        raise
    except Exception:
        logger.exception("Reading a provider's model list failed")
        raise ModelListError("The provider's answer could not be read.") from None
    return sorted(models, key=lambda model: model["id"])


def list_models(provider: str, api_key: str) -> list[dict]:
    """The chat models a key offers. Raises ModelListError."""
    lister = CHAT_LISTERS.get(provider)
    if lister is None:
        raise ModelListError("This provider's models cannot be listed; type the model id.")
    models = _run(lister, api_key)
    if not models:
        # An empty answer is far more likely a changed or broken reply than a
        # key with no models, and acting on it would drop every enabled model.
        raise ModelListError("The provider listed no chat models for this key.")
    return models


def list_embedding_models(provider: str, api_key: str) -> list[dict]:
    """The embedding models a key offers. Raises ModelListError."""
    lister = EMBEDDING_LISTERS.get(provider)
    if lister is None:
        raise ModelListError("This provider has no embedding models that can be listed.")
    return _run(lister, api_key)

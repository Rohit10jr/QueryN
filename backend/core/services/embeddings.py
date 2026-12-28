"""The embedding model behind long-term memory, chosen by an admin.

Memory finds what to recall by comparing vectors. The model that makes those
vectors is not named in the code: an admin picks a provider and a model, with
either the key already saved for that provider's chat models or a key of its
own. With none chosen, memory is off and everything else works.

The vector column holds `EMBEDDING_DIMS` numbers. A model is accepted only if
it produces exactly that many, which `check` proves by embedding one phrase
before the choice is saved. Where a provider lets the size be requested, it is.
"""

from __future__ import annotations

import hashlib
import logging
import threading

from langchain.embeddings import init_embeddings
from langchain_core.embeddings import Embeddings

from core.model_config import EMBEDDING_DIMS
from core.services import llm, model_listing

logger = logging.getLogger(__name__)

# The parameter with which a provider is asked for a vector size. A provider
# that is not here always answers with its model's own size.
DIMENSION_PARAMS = {
    "google_genai": "output_dimensionality",
    "openai": "dimensions",
}


# Without these a provider's client waits minutes and retries many times,
# holding a request while an admin waits for an answer.
CLIENT_PARAMS = {
    "openai": {"timeout": 30, "max_retries": 1},
    "mistralai": {"timeout": 30, "max_retries": 1},
}


class EmbeddingsNotConfigured(Exception):
    """No embedding model is chosen, or it has no API key."""

    def __init__(self):
        super().__init__("Memory is off: an admin has not set up an embedding model.")


class EmbeddingCheckError(Exception):
    """An embedding model cannot be used. The message is written for the admin."""


def providers() -> dict[str, llm.ProviderSpec]:
    """Installed providers that have embedding models."""
    return {
        slug: spec
        for slug, spec in llm.installed_providers().items()
        if slug in model_listing.EMBEDDING_LISTERS
    }


def build(provider: str, model: str, api_key: str, *, pin_dims: bool) -> Embeddings:
    params = {"api_key": api_key, **CLIENT_PARAMS.get(provider, {})}
    if pin_dims and provider in DIMENSION_PARAMS:
        params[DIMENSION_PARAMS[provider]] = EMBEDDING_DIMS
    return init_embeddings(model, provider=provider, **params)


def _size_with(provider: str, model: str, api_key: str, *, pin_dims: bool) -> int:
    return len(build(provider, model, api_key, pin_dims=pin_dims).embed_query("dimension check"))


def _refusal(error: Exception) -> EmbeddingCheckError:
    """Why the provider refused, without repeating its text (it may quote the key)."""
    status = getattr(error, "status_code", None) or getattr(
        getattr(error, "response", None), "status_code", None
    )
    text = str(error)
    if status in (401, 403) or "API_KEY_INVALID" in text or "API key not valid" in text:
        return EmbeddingCheckError("The provider rejected this API key.")
    if status == 404 or "NOT_FOUND" in text:
        return EmbeddingCheckError("The provider does not have this embedding model.")
    detail = f"{type(error).__name__}, {status}" if status else type(error).__name__
    return EmbeddingCheckError(f"The provider could not embed with this model ({detail}).")


def check(provider: str, model: str, api_key: str) -> bool:
    """Prove a model works and produces `EMBEDDING_DIMS` numbers.

    Returns whether the size has to be requested (`pin_dims`). Raises
    EmbeddingCheckError when the key or model is refused, or the size is wrong.
    """
    if provider not in providers():
        raise EmbeddingCheckError("This provider has no embedding models.")
    attempts = [True, False] if provider in DIMENSION_PARAMS else [False]
    size = None
    refusals: dict[bool, Exception] = {}
    for pin_dims in attempts:
        try:
            size = _size_with(provider, model, api_key, pin_dims=pin_dims)
        except Exception as e:  # a provider library raises its own types
            logger.info("Embedding check failed (%s)", type(e).__name__)
            refusals[pin_dims] = e
            continue
        if size == EMBEDDING_DIMS:
            return pin_dims
    if size is None:
        raise _refusal(next(iter(refusals.values())))
    message = f"This model produces vectors of {size} numbers. Memory needs {EMBEDDING_DIMS}, "
    if True in refusals:
        # The model may well support the size; asking for it is what failed,
        # perhaps only for now (a rate limit, a timeout).
        asked = _refusal(refusals[True])
        raise EmbeddingCheckError(f"{message}and asking it for that size failed: {asked}")
    raise EmbeddingCheckError(
        f"{message}so choose a model that produces that size or can be asked for it."
    )


class ConfiguredEmbeddings(Embeddings):
    """Embeds with whatever model the admin has chosen right now.

    The memory store is built once, when the process starts, and keeps this
    object. Looking the model up on each call lets the admin's choice take
    effect without a restart.
    """

    def __init__(self):
        self._lock = threading.Lock()
        self._built: dict[tuple, Embeddings] = {}

    def _model(self) -> Embeddings:
        config = llm.embedding_config()
        if config is None:
            raise EmbeddingsNotConfigured()
        fingerprint = hashlib.sha256(config.api_key.encode()).hexdigest()[:16]
        key = (config.provider, config.model, fingerprint, config.pin_dims)
        with self._lock:
            if key not in self._built:
                self._built = {
                    key: build(
                        config.provider, config.model, config.api_key, pin_dims=config.pin_dims
                    )
                }
            return self._built[key]

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return self._model().embed_documents(texts)

    def embed_query(self, text: str) -> list[float]:
        return self._model().embed_query(text)


def is_enabled() -> bool:
    return llm.embedding_config() is not None

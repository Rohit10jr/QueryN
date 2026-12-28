"""Shared pytest fixtures for the whole test suite.

This file lives at the project root so every test under any directory picks
it up automatically. Keep fixtures minimal and reusable — test-specific setup
belongs in a fixture next to the test, not here.
"""

from __future__ import annotations

import pytest
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient


@pytest.fixture
def api_client() -> APIClient:
    """Unauthenticated DRF client. Use for public endpoints (signup, healthz)."""
    return APIClient()


@pytest.fixture
def user(db):
    """A regular authenticated user. `db` enables DB access for this test."""
    User = get_user_model()
    return User.objects.create_user(
        email="alice@example.com",
        password="testpass123",  # pragma: allowlist secret
        first_name="Alice",
        last_name="Smith",
    )


@pytest.fixture
def authed_client(api_client: APIClient, user) -> APIClient:
    """API client pre-authenticated as `user`. JWT issued via rest_framework_simplejwt."""
    from rest_framework_simplejwt.tokens import RefreshToken

    token = RefreshToken.for_user(user)
    api_client.credentials(HTTP_AUTHORIZATION=f"Bearer {token.access_token}")
    return api_client


# ── Chat models ─────────────────────────────────────────────────────
# Models are set up by an admin and stored in the database. Tests that use
# the database get a small, fake setup so routes that need a model work; no
# test calls a model. Mark a test `no_models` to start with nothing set up.

TEST_PROVIDER = "groq"
TEST_MODELS = ("test-model-large", "test-model-small")
TEST_DEFAULT_MODEL = f"{TEST_PROVIDER}:{TEST_MODELS[0]}"
TEST_OTHER_MODEL = f"{TEST_PROVIDER}:{TEST_MODELS[1]}"

TEST_EMBEDDING_PROVIDER = "google_genai"
TEST_EMBEDDING_MODEL = "test-embedding"


@pytest.fixture
def models_configured(db):
    """One provider with two enabled models; the first is the default chat model."""
    from core.models import ModelProvider, ModelSettings

    ModelProvider.objects.create(
        provider=TEST_PROVIDER,
        api_key="test-key",  # pragma: allowlist secret
        available_models=[{"id": model, "enabled": True} for model in TEST_MODELS],
    )
    ModelSettings.objects.create(
        chat_model=TEST_DEFAULT_MODEL,
        embedding_provider=TEST_EMBEDDING_PROVIDER,
        embedding_model=TEST_EMBEDDING_MODEL,
        embedding_same_key=False,
        embedding_api_key="test-embedding-key",  # pragma: allowlist secret
        memory_embedding=f"{TEST_EMBEDDING_PROVIDER}:{TEST_EMBEDDING_MODEL}",
    )


@pytest.fixture(autouse=True)
def memory_store(monkeypatch):
    """An in-memory stand-in for the memory store: no database, no embedding call."""
    from langgraph.store.memory import InMemoryStore

    from core.services import memory

    fake = InMemoryStore()
    monkeypatch.setattr(memory, "store", fake)
    return fake


@pytest.fixture(autouse=True)
def _chat_model_setup(request):
    from core.services import llm

    llm.clear_cache()
    uses_database = "db" in request.fixturenames or request.node.get_closest_marker("django_db")
    if uses_database and not request.node.get_closest_marker("no_models"):
        request.getfixturevalue("models_configured")
    yield
    llm.clear_cache()

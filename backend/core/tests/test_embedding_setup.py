"""The embedding model behind memory is chosen by an admin.

No provider is called: the model that would embed is replaced by a stand-in
that returns vectors of a chosen size.
"""

from __future__ import annotations

import importlib

import pytest
from django.apps import apps
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient

from conftest import TEST_EMBEDDING_MODEL, TEST_EMBEDDING_PROVIDER
from core.model_config import EMBEDDING_DIMS
from core.models import ModelProvider, ModelSettings
from core.services import embeddings, llm
from core.services import memory as ltm
from core.services.model_listing import ModelListError

BASE = "/api/admin/models/"
URL = BASE + "embedding/"
OWN_KEY = "own-embedding-key-0123456789"  # pragma: allowlist secret
PROVIDER_KEY = "provider-key-abcdefghij"  # pragma: allowlist secret

pytestmark = pytest.mark.django_db


class FakeEmbedder:
    def __init__(self, size):
        self.size = size

    def embed_query(self, _text):
        return [0.0] * self.size

    def embed_documents(self, texts):
        return [[0.0] * self.size for _ in texts]


@pytest.fixture
def built(mocker):
    """Stand-in for building an embedding model. `built.sizes` maps
    (model, size was requested) to the vector size it answers with."""
    mock = mocker.patch("core.services.embeddings.init_embeddings")
    mock.sizes = {}
    mock.fail = None

    def build(model, *, provider, **params):
        if mock.fail:
            raise mock.fail
        pinned = any(name in params for name in embeddings.DIMENSION_PARAMS.values())
        default = EMBEDDING_DIMS if pinned else 3072
        return FakeEmbedder(mock.sizes.get((model, pinned), default))

    mock.side_effect = build
    return mock


@pytest.fixture
def admin_client(db):
    admin = get_user_model().objects.create_superuser(
        email="admin@example.com",
        password="adminpass123",  # pragma: allowlist secret
    )
    client = APIClient()
    client.force_authenticate(admin)
    return client


@pytest.fixture(autouse=True)
def no_keys_in_environment(monkeypatch):
    for spec in llm.PROVIDERS.values():
        for name in spec.env_vars:
            monkeypatch.delenv(name, raising=False)


@pytest.fixture
def memory_off():
    ModelSettings.objects.update(embedding_provider="", embedding_model="", memory_embedding="")
    llm.clear_cache()


def put(client, **body):
    return client.put(URL, body, format="json")


def embedding_of(client) -> dict:
    return client.get(BASE).json()["embedding"]


# ── Who may use it ──────────────────────────────────────────────────


def test_only_an_admin_can_choose_the_embedding_model(authed_client, built):
    assert put(authed_client, provider="openai", model="m", api_key=OWN_KEY).status_code == 403
    assert authed_client.post(URL + "models/", {"provider": "openai"}).status_code == 403
    assert APIClient().put(URL, {}, format="json").status_code == 401


# ── Choosing a model ────────────────────────────────────────────────


def test_a_model_with_its_own_key_is_checked_and_saved(admin_client, built, memory_off):
    response = put(
        admin_client, provider="openai", model="embed-small", same_key=False, api_key=OWN_KEY
    )

    assert response.status_code == 200
    embedding = response.json()["embedding"]
    assert embedding["provider"] == "openai" and embedding["model"] == "embed-small"
    assert embedding["same_key"] is False and embedding["enabled"] is True
    assert embedding["key_source"] == "own" and embedding["key_preview"] == "…6789"
    assert OWN_KEY not in response.content.decode()
    config = llm.embedding_config()
    assert (config.provider, config.model, config.api_key) == ("openai", "embed-small", OWN_KEY)
    # The size memory stores was asked for, and that is remembered.
    assert config.pin_dims is True
    assert built.call_args.kwargs["dimensions"] == EMBEDDING_DIMS


def test_the_same_key_as_the_chat_provider_can_be_used(admin_client, built, memory_off):
    ModelProvider.objects.create(provider="openai", api_key=PROVIDER_KEY)
    llm.clear_cache()

    response = put(admin_client, provider="openai", model="embed-small", same_key=True)

    assert response.status_code == 200
    embedding = response.json()["embedding"]
    assert embedding["same_key"] is True and embedding["key_source"] == "provider"
    assert llm.embedding_config().api_key == PROVIDER_KEY
    assert ModelSettings.objects.get().embedding_api_key == ""


def test_the_same_key_may_come_from_the_environment(admin_client, built, memory_off, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", PROVIDER_KEY)

    response = put(admin_client, provider="google_genai", model="embed-1", same_key=True)

    assert response.status_code == 200
    assert response.json()["embedding"]["key_source"] == "environment"
    assert llm.embedding_config().api_key == PROVIDER_KEY


def test_the_same_key_needs_the_provider_to_have_a_key(admin_client, built, memory_off):
    response = put(admin_client, provider="openai", model="embed-small", same_key=True)

    assert response.status_code == 400
    assert "no API key" in response.json()["error"]
    assert llm.embedding_config() is None


def test_a_model_of_the_wrong_size_is_rejected_and_the_admin_is_told(
    admin_client, built, memory_off
):
    built.sizes = {("small-vectors", False): 1024}

    response = put(
        admin_client, provider="mistralai", model="small-vectors", same_key=False, api_key=OWN_KEY
    )

    assert response.status_code == 400
    assert response.json()["error"].startswith("This model produces vectors of 1024 numbers.")
    assert str(EMBEDDING_DIMS) in response.json()["error"]
    assert ModelSettings.objects.get().embedding_provider == ""
    assert llm.embedding_config() is None


def test_a_model_that_ignores_the_requested_size_is_rejected(admin_client, built, memory_off):
    built.sizes = {("fixed-768", True): 768, ("fixed-768", False): 768}

    response = put(
        admin_client, provider="openai", model="fixed-768", same_key=False, api_key=OWN_KEY
    )

    assert response.status_code == 400
    assert "768" in response.json()["error"]


def test_a_model_of_the_right_size_that_refuses_a_size_request_is_accepted(
    admin_client, built, memory_off
):
    """Some models are already the right size and reject being asked for one."""

    def build(model, *, provider, **params):
        if "dimensions" in params:
            raise ValueError("This model does not support specifying dimensions.")
        return FakeEmbedder(EMBEDDING_DIMS)

    built.side_effect = build

    response = put(
        admin_client, provider="openai", model="native-1536", same_key=False, api_key=OWN_KEY
    )

    assert response.status_code == 200
    assert llm.embedding_config().pin_dims is False


def test_a_rejected_key_is_reported_without_the_providers_text(admin_client, built, memory_off):
    class Refused(Exception):
        status_code = 401

    built.fail = Refused(f"Incorrect API key provided: {OWN_KEY}")

    response = put(
        admin_client, provider="openai", model="embed-small", same_key=False, api_key=OWN_KEY
    )

    assert response.status_code == 400
    assert response.json()["error"] == "The provider rejected this API key."
    assert llm.embedding_config() is None


@pytest.mark.parametrize(
    "body",
    [
        {"provider": "groq", "model": "m", "api_key": OWN_KEY},  # has no embedding models
        {"provider": "nobody", "model": "m", "api_key": OWN_KEY},
        {"provider": ["openai"], "model": "m"},
        {"provider": "openai", "model": "", "api_key": OWN_KEY},
        {"provider": "openai", "model": "two words", "api_key": OWN_KEY},
        {"provider": "openai", "model": "m", "same_key": False, "api_key": 5},
        {"provider": "openai", "model": "m", "same_key": False},
    ],
)
def test_a_choice_that_makes_no_sense_is_refused(admin_client, built, memory_off, body):
    response = admin_client.put(URL, body, format="json")

    assert response.status_code == 400
    assert llm.embedding_config() is None
    built.assert_not_called()


def test_only_providers_with_embedding_models_are_offered(admin_client):
    offered = {p["provider"] for p in embedding_of(admin_client)["providers"]}

    assert offered == {"google_genai", "openai", "mistralai"}


# ── Memories that already exist ─────────────────────────────────────


def test_another_model_is_refused_while_memories_exist(admin_client, built, user):
    ltm.create_memory(user.id, "Prefers PostgreSQL")

    response = put(
        admin_client, provider="openai", model="embed-small", same_key=False, api_key=OWN_KEY
    )

    assert response.status_code == 409
    assert "not supported yet" in response.json()["error"]
    assert llm.embedding_config().model == TEST_EMBEDDING_MODEL
    built.assert_not_called()
    assert embedding_of(admin_client)["locked_to"] == (
        f"{TEST_EMBEDDING_PROVIDER}:{TEST_EMBEDDING_MODEL}"
    )


def test_the_key_of_the_same_model_can_be_changed_while_memories_exist(admin_client, built, user):
    ltm.create_memory(user.id, "Prefers PostgreSQL")

    response = put(
        admin_client,
        provider=TEST_EMBEDDING_PROVIDER,
        model=TEST_EMBEDDING_MODEL,
        same_key=False,
        api_key=OWN_KEY,
    )

    assert response.status_code == 200
    assert llm.embedding_config().api_key == OWN_KEY


def test_memory_turned_off_can_only_come_back_with_the_model_it_was_made_with(
    admin_client, built, user
):
    ltm.create_memory(user.id, "Prefers PostgreSQL")
    assert put(admin_client, provider="").status_code == 200
    assert llm.embedding_config() is None

    other = put(admin_client, provider="openai", model="x", same_key=False, api_key=OWN_KEY)
    same = put(
        admin_client,
        provider=TEST_EMBEDDING_PROVIDER,
        model=TEST_EMBEDDING_MODEL,
        same_key=False,
        api_key=OWN_KEY,
    )

    assert other.status_code == 409
    assert same.status_code == 200


def test_any_model_can_be_chosen_once_no_memories_are_left(admin_client, built, user):
    memory = ltm.create_memory(user.id, "Prefers PostgreSQL")
    ltm.delete_memory(user.id, memory["id"])

    response = put(
        admin_client, provider="openai", model="embed-small", same_key=False, api_key=OWN_KEY
    )

    assert response.status_code == 200
    assert embedding_of(admin_client)["locked_to"] == ""


# ── Memory off ──────────────────────────────────────────────────────


def test_with_no_embedding_model_memory_is_off_and_the_rest_works(
    authed_client, user, memory_off, mocker
):
    extractor = mocker.patch("core.services.memory._extractor")

    assert ltm.is_enabled() is False
    assert ltm.recall(user.id, "anything") == []
    assert ltm.extract_and_store(user.id, "I am a data engineer", "Noted.") == 0
    extractor.assert_not_called()  # no model call is paid for nothing

    listing = authed_client.get("/api/memories/")
    assert listing.status_code == 200
    assert listing.json() == {"memories": [], "enabled": False}

    refused = authed_client.post("/api/memories/", {"content": "Prefers CTEs"}, format="json")
    assert refused.status_code == 400
    assert refused.json()["error"].startswith("Memory is off")


def test_memories_stay_listed_and_deletable_while_memory_is_off(authed_client, user):
    memory = ltm.create_memory(user.id, "Prefers PostgreSQL")
    ModelSettings.objects.update(embedding_provider="", embedding_model="")
    llm.clear_cache()

    listed = authed_client.get("/api/memories/").json()
    deleted = authed_client.delete(f"/api/memories/{memory['id']}/")

    assert [m["content"] for m in listed["memories"]] == ["Prefers PostgreSQL"]
    assert listed["enabled"] is False
    assert deleted.status_code in (200, 204)


def test_the_listing_says_memory_is_on_when_a_model_is_set_up(authed_client):
    assert authed_client.get("/api/memories/").json()["enabled"] is True


def test_removing_the_provider_whose_key_is_shared_turns_memory_off(admin_client, built):
    ModelProvider.objects.create(provider="openai", api_key=PROVIDER_KEY)
    ModelSettings.objects.update(memory_embedding="")
    llm.clear_cache()
    put(admin_client, provider="openai", model="embed-small", same_key=True)
    assert ltm.is_enabled() is True

    admin_client.delete(BASE + "providers/openai/")

    assert ltm.is_enabled() is False
    assert embedding_of(admin_client)["key_source"] == "none"


def test_the_embedder_follows_the_admins_choice_without_a_restart(built, memory_off):
    embedder = embeddings.ConfiguredEmbeddings()
    with pytest.raises(embeddings.EmbeddingsNotConfigured):
        embedder.embed_query("hello")

    ModelSettings.objects.update(
        embedding_provider="openai",
        embedding_model="embed-small",
        embedding_same_key=False,
        embedding_api_key=OWN_KEY,
        embedding_pin_dims=True,
    )
    llm.clear_cache()

    assert len(embedder.embed_query("hello")) == EMBEDDING_DIMS
    assert built.call_args.args == ("embed-small",)
    assert built.call_args.kwargs == {
        "provider": "openai",
        "api_key": OWN_KEY,
        "dimensions": EMBEDDING_DIMS,
        **embeddings.CLIENT_PARAMS["openai"],
    }
    embedder.embed_query("again")
    assert built.call_count == 1  # built once, then reused


def test_changing_the_default_models_leaves_the_embedding_choice_alone(admin_client):
    admin_client.put(BASE + "settings/", {"background_mode": "per_job"}, format="json")

    row = ModelSettings.objects.get()
    assert row.embedding_model == TEST_EMBEDDING_MODEL and row.embedding_api_key


# ── Listing a provider's embedding models ───────────────────────────


def test_the_embedding_models_of_a_provider_are_listed_with_a_typed_key(admin_client, mocker):
    listing = mocker.patch(
        "core.services.model_listing.list_embedding_models",
        return_value=[{"id": "embed-a", "name": "Embed A", "context_window": None}],
    )

    response = admin_client.post(
        URL + "models/",
        {"provider": "openai", "same_key": False, "api_key": OWN_KEY},
        format="json",
    )

    assert response.json() == {"models": [{"id": "embed-a", "name": "Embed A"}]}
    listing.assert_called_once_with("openai", OWN_KEY)


def test_listing_reports_a_rejected_key(admin_client, mocker):
    mocker.patch(
        "core.services.model_listing.list_embedding_models",
        side_effect=ModelListError("The provider rejected this API key.", invalid_key=True),
    )

    response = admin_client.post(
        URL + "models/",
        {"provider": "openai", "same_key": False, "api_key": OWN_KEY},
        format="json",
    )

    assert response.status_code == 400
    assert response.json()["error"] == "The provider rejected this API key."


def test_listing_without_any_key_asks_for_one(admin_client):
    response = admin_client.post(URL + "models/", {"provider": "openai"}, format="json")

    assert response.status_code == 400
    assert "no API key" in response.json()["error"]


# ── Upgrading ───────────────────────────────────────────────────────


def _run_upgrade_step():
    migration = importlib.import_module("core.migrations.0010_embedding_model")
    migration.keep_the_embedding_model_of_an_upgraded_installation(apps, None)
    llm.clear_cache()
    return migration


@pytest.mark.no_models
def test_an_upgraded_installation_keeps_the_embedding_model_it_was_using(monkeypatch, user):
    monkeypatch.setenv("GEMINI_API_KEY", PROVIDER_KEY)

    migration = _run_upgrade_step()

    config = llm.embedding_config()
    assert (config.provider, config.model) == (
        migration.LEGACY_EMBEDDING_PROVIDER,
        migration.LEGACY_EMBEDDING_MODEL,
    )
    assert config.api_key == PROVIDER_KEY and config.pin_dims is True
    assert ModelSettings.objects.get().embedding_api_key == ""  # the key stays in the environment


@pytest.mark.no_models
def test_an_upgrade_without_the_key_leaves_memory_off_but_remembers_the_model(user):
    migration = _run_upgrade_step()

    row = ModelSettings.objects.get()
    assert llm.embedding_config() is None
    assert row.memory_embedding == (
        f"{migration.LEGACY_EMBEDDING_PROVIDER}:{migration.LEGACY_EMBEDDING_MODEL}"
    )


@pytest.mark.no_models
def test_a_new_installation_starts_with_memory_off(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", PROVIDER_KEY)

    _run_upgrade_step()

    assert not ModelSettings.objects.exists()
    assert llm.embedding_config() is None


# ── Found in review ─────────────────────────────────────────────────


@pytest.mark.parametrize("body", [{}, {"provider": None}, {"provider": 0}, {"model": "m"}])
def test_a_request_without_a_provider_does_not_turn_memory_off(admin_client, built, body):
    response = admin_client.put(URL, body, format="json")

    assert response.status_code == 400
    row = ModelSettings.objects.get()
    assert row.embedding_model == TEST_EMBEDDING_MODEL and row.embedding_api_key


def test_a_memory_stored_while_the_model_was_being_checked_blocks_the_change(
    admin_client, built, user
):
    """The check of a new model is slow; a chat turn can store a memory meanwhile."""

    def build(model, *, provider, **params):
        ltm.create_memory(user.id, "Stored while the admin was waiting")
        return FakeEmbedder(EMBEDDING_DIMS)

    built.side_effect = build

    response = put(
        admin_client, provider="openai", model="embed-small", same_key=False, api_key=OWN_KEY
    )

    assert response.status_code == 409
    assert llm.embedding_config().model == TEST_EMBEDDING_MODEL


def test_when_the_memory_store_cannot_be_read_the_model_is_not_changed(admin_client, built, mocker):
    mocker.patch("core.services.memory.has_memories", side_effect=RuntimeError("pool timeout"))

    response = put(
        admin_client, provider="openai", model="embed-small", same_key=False, api_key=OWN_KEY
    )

    assert response.status_code == 503
    assert llm.embedding_config().model == TEST_EMBEDDING_MODEL
    built.assert_not_called()
    # And the page shows the model as locked rather than free to change.
    assert embedding_of(admin_client)["locked_to"]


def test_before_the_memory_tables_exist_there_are_no_memories(mocker):
    from psycopg.errors import UndefinedTable

    store = mocker.Mock()
    store.search.side_effect = UndefinedTable("no table")
    mocker.patch.object(ltm, "store", store)

    assert ltm.has_memories() is False


def test_a_failed_size_request_is_not_reported_as_a_model_of_the_wrong_size(
    admin_client, built, memory_off
):
    """A rate limit on the first try must not read as "this model is 3072 wide"."""

    class Busy(Exception):
        status_code = 429

    def build(model, *, provider, **params):
        if "output_dimensionality" in params:
            raise Busy("slow down")
        return FakeEmbedder(3072)

    built.side_effect = build
    ModelProvider.objects.create(provider="google_genai", api_key=PROVIDER_KEY)
    llm.clear_cache()

    response = put(admin_client, provider="google_genai", model="embed-1", same_key=True)

    assert response.status_code == 400
    error = response.json()["error"]
    assert "asking it for that size failed" in error and "Busy, 429" in error


def test_the_real_clients_are_built_with_the_names_they_understand():
    """No stand-in here: the installed provider packages build the model, offline."""
    google = embeddings.build("google_genai", "embed-1", OWN_KEY, pin_dims=True)
    openai = embeddings.build("openai", "embed-2", OWN_KEY, pin_dims=True)
    unpinned = embeddings.build("openai", "embed-2", OWN_KEY, pin_dims=False)

    assert google.output_dimensionality == EMBEDDING_DIMS
    assert google.google_api_key.get_secret_value() == OWN_KEY
    assert openai.dimensions == EMBEDDING_DIMS and openai.max_retries == 1
    assert openai.openai_api_key.get_secret_value() == OWN_KEY
    assert unpinned.dimensions is None
    assert OWN_KEY not in repr(google) and OWN_KEY not in repr(openai)


def test_a_memory_that_cannot_be_embedded_is_reported_not_crashed(authed_client, mocker):
    store = mocker.Mock()
    store.put.side_effect = RuntimeError(f"401 Incorrect API key {OWN_KEY}")
    mocker.patch.object(ltm, "store", store)

    response = authed_client.post("/api/memories/", {"content": "Prefers CTEs"}, format="json")

    assert response.status_code == 502
    assert OWN_KEY not in response.content.decode()

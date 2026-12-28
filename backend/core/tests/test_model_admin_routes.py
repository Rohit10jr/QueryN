"""The admin routes that set up providers, models and defaults.

The provider's "list models" call is replaced by a test double, so no request
leaves the process.
"""

from __future__ import annotations

import pytest
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient

from conftest import TEST_DEFAULT_MODEL, TEST_OTHER_MODEL
from core.models import ModelProvider, ModelSettings
from core.services import llm
from core.services.model_listing import ModelListError

BASE = "/api/admin/models/"
SAVED_KEY = "sk-saved-key-0123456789"  # pragma: allowlist secret
ENV_KEY = "sk-env-key-abcdefghij"  # pragma: allowlist secret
LISTED = [
    {"id": "big", "name": "Big", "context_window": 200000, "max_output_tokens": 8000},
    {"id": "small", "name": "Small", "context_window": None, "max_output_tokens": None},
]

pytestmark = pytest.mark.django_db


@pytest.fixture
def admin_client(db):
    admin = get_user_model().objects.create_superuser(
        email="admin@example.com",
        password="adminpass123",  # pragma: allowlist secret
    )
    client = APIClient()
    client.force_authenticate(admin)
    return client


@pytest.fixture
def listing(mocker):
    """Stand-in for asking a provider for its models."""
    return mocker.patch("core.services.model_listing.list_models", return_value=LISTED)


@pytest.fixture(autouse=True)
def no_keys_in_environment(monkeypatch):
    for spec in llm.PROVIDERS.values():
        for name in spec.env_vars:
            monkeypatch.delenv(name, raising=False)


def provider_in(body: dict, slug: str) -> dict:
    return next(p for p in body["providers"] if p["provider"] == slug)


# ── Who may use them ────────────────────────────────────────────────

ROUTES = [
    ("get", BASE),
    ("post", BASE + "providers/"),
    ("patch", BASE + "providers/groq/"),
    ("delete", BASE + "providers/groq/"),
    ("post", BASE + "providers/groq/refresh/"),
    ("put", BASE + "settings/"),
]


@pytest.mark.parametrize(("method", "url"), ROUTES)
def test_the_admin_routes_refuse_everyone_but_an_admin(method, url, authed_client):
    assert getattr(APIClient(), method)(url).status_code == 401
    assert getattr(authed_client, method)(url, {}, format="json").status_code == 403
    assert ModelProvider.objects.count() == 1  # nothing was changed


def test_whoami_says_who_is_an_admin(admin_client, authed_client):
    assert admin_client.get("/api/whoami/").json()["is_admin"] is True
    assert authed_client.get("/api/whoami/").json()["is_admin"] is False


# ── Reading ─────────────────────────────────────────────────────────


def test_the_admin_sees_providers_models_and_settings(admin_client):
    body = admin_client.get(BASE).json()

    assert {p["provider"] for p in body["available_providers"]} == set(llm.PROVIDERS)
    groq = provider_in(body, "groq")
    assert groq["label"] == "Groq"
    assert groq["key_source"] == "saved"
    assert [m["id"] for m in groq["models"] if m["enabled"]] == [
        "test-model-large",
        "test-model-small",
    ]
    assert body["settings"]["chat_model"] == TEST_DEFAULT_MODEL
    assert body["default_model"] == TEST_DEFAULT_MODEL


def test_a_key_is_never_returned_only_a_preview(admin_client, listing):
    admin_client.post(
        BASE + "providers/", {"provider": "openai", "api_key": SAVED_KEY}, format="json"
    )

    text = admin_client.get(BASE).content.decode()

    assert SAVED_KEY not in text
    assert provider_in(admin_client.get(BASE).json(), "openai")["key_preview"] == "…6789"


def test_a_short_key_shows_almost_nothing():
    from core.model_views import key_preview

    assert key_preview("") == ""
    assert key_preview("abcdefgh") == "…"


# ── Adding a provider ───────────────────────────────────────────────


def test_adding_a_provider_checks_the_key_and_lists_its_models(admin_client, listing):
    response = admin_client.post(
        BASE + "providers/", {"provider": "openai", "api_key": f"  {SAVED_KEY} "}, format="json"
    )

    assert response.status_code == 201
    listing.assert_called_once_with("openai", SAVED_KEY)
    row = ModelProvider.objects.get(provider="openai")
    assert row.api_key == SAVED_KEY
    openai = provider_in(response.json(), "openai")
    assert [m["id"] for m in openai["models"]] == ["big", "small"]
    assert not any(m["enabled"] for m in openai["models"])  # the admin chooses
    assert openai["models"][0]["context_window"] == 200000


def test_a_key_the_provider_rejects_is_not_saved(admin_client, listing):
    listing.side_effect = ModelListError("The provider rejected this API key.", invalid_key=True)

    response = admin_client.post(
        BASE + "providers/", {"provider": "openai", "api_key": SAVED_KEY}, format="json"
    )

    assert response.status_code == 400
    assert response.json() == {"error": "The provider rejected this API key."}
    assert not ModelProvider.objects.filter(provider="openai").exists()


def test_a_provider_can_be_added_with_the_key_from_the_environment(
    admin_client, listing, monkeypatch
):
    monkeypatch.setenv("OPENAI_API_KEY", ENV_KEY)

    response = admin_client.post(BASE + "providers/", {"provider": "openai"}, format="json")

    assert response.status_code == 201
    listing.assert_called_once_with("openai", ENV_KEY)
    assert ModelProvider.objects.get(provider="openai").api_key == ""
    assert provider_in(response.json(), "openai")["key_source"] == "environment"


@pytest.mark.parametrize(
    ("body", "status", "message"),
    [
        ({"provider": "made-up", "api_key": SAVED_KEY}, 400, "Unknown provider."),
        ({"provider": "openai"}, 400, "Enter an API key for this provider."),
        ({"provider": "groq", "api_key": SAVED_KEY}, 409, "already been added"),
    ],
)
def test_a_provider_that_cannot_be_added_is_refused(admin_client, listing, body, status, message):
    response = admin_client.post(BASE + "providers/", body, format="json")

    assert response.status_code == status
    assert message in response.json()["error"]
    listing.assert_not_called()


# ── Changing a provider ─────────────────────────────────────────────


def add_openai(admin_client):
    admin_client.post(
        BASE + "providers/", {"provider": "openai", "api_key": SAVED_KEY}, format="json"
    )


def test_enabling_models_makes_them_available_to_users(admin_client, listing, authed_client):
    add_openai(admin_client)

    response = admin_client.patch(
        BASE + "providers/openai/", {"enabled_models": ["small"]}, format="json"
    )

    assert response.status_code == 200
    ids = [m["id"] for m in authed_client.get("/api/models/").json()["models"]]
    assert ids == [TEST_DEFAULT_MODEL, TEST_OTHER_MODEL, "openai:small"]


def test_a_model_the_provider_does_not_have_cannot_be_enabled(admin_client, listing):
    add_openai(admin_client)

    response = admin_client.patch(
        BASE + "providers/openai/", {"enabled_models": ["small", "invented"]}, format="json"
    )

    assert response.status_code == 400
    assert "invented" in response.json()["error"]
    assert not any(
        m["enabled"] for m in ModelProvider.objects.get(provider="openai").available_models
    )


def test_a_model_can_be_added_by_hand_and_removed(admin_client, listing):
    add_openai(admin_client)

    body = admin_client.patch(
        BASE + "providers/openai/", {"add_models": ["  ft:custom-model "]}, format="json"
    ).json()
    custom = next(m for m in provider_in(body, "openai")["models"] if m["id"] == "ft:custom-model")
    assert custom["enabled"] and custom["custom"]

    body = admin_client.patch(
        BASE + "providers/openai/", {"remove_models": ["ft:custom-model", "big"]}, format="json"
    ).json()
    # Only a hand-added model can be removed; a listed one stays.
    assert [m["id"] for m in provider_in(body, "openai")["models"]] == ["big", "small"]


@pytest.mark.parametrize("bad", ["", "   ", "has space", "x" * 200, 7, None])
def test_a_hand_typed_model_id_must_be_sensible(admin_client, listing, bad):
    add_openai(admin_client)

    response = admin_client.patch(BASE + "providers/openai/", {"add_models": [bad]}, format="json")

    assert response.status_code == 400


def test_changing_the_key_checks_the_new_one_first(admin_client, listing):
    add_openai(admin_client)
    admin_client.patch(BASE + "providers/openai/", {"enabled_models": ["big"]}, format="json")
    listing.reset_mock()
    listing.side_effect = ModelListError("The provider rejected this API key.", invalid_key=True)

    refused = admin_client.patch(
        BASE + "providers/openai/", {"api_key": SAVED_KEY.upper()}, format="json"
    )

    assert refused.status_code == 400
    assert ModelProvider.objects.get(provider="openai").api_key == SAVED_KEY

    listing.side_effect = None
    new_key = "sk-new-key-9876543210"  # pragma: allowlist secret
    accepted = admin_client.patch(BASE + "providers/openai/", {"api_key": new_key}, format="json")

    assert accepted.status_code == 200
    row = ModelProvider.objects.get(provider="openai")
    assert row.api_key == new_key
    assert [m["id"] for m in row.available_models if m["enabled"]] == ["big"]  # kept


def test_the_saved_key_cannot_be_removed_when_there_is_no_other(admin_client, listing):
    add_openai(admin_client)

    response = admin_client.patch(BASE + "providers/openai/", {"api_key": ""}, format="json")

    assert response.status_code == 400
    assert ModelProvider.objects.get(provider="openai").api_key == SAVED_KEY


def test_refreshing_keeps_what_was_enabled_and_drops_what_is_gone(admin_client, listing):
    add_openai(admin_client)
    admin_client.patch(
        BASE + "providers/openai/",
        {"enabled_models": ["big", "small"], "add_models": ["typed-by-hand"]},
        format="json",
    )
    listing.return_value = [LISTED[0], {"id": "brand-new", "name": "Brand new"}]

    body = admin_client.post(BASE + "providers/openai/refresh/").json()

    models = {m["id"]: m for m in provider_in(body, "openai")["models"]}
    assert {i: m["enabled"] for i, m in models.items()} == {
        "big": True,
        "brand-new": False,
        "typed-by-hand": True,
        # Enabled but no longer listed: kept, and marked, rather than dropped.
        "small": True,
    }
    assert models["small"]["unlisted"] is True and models["big"]["unlisted"] is False


def test_a_disabled_model_that_is_no_longer_listed_is_dropped(admin_client, listing):
    add_openai(admin_client)
    listing.return_value = [LISTED[0]]

    body = admin_client.post(BASE + "providers/openai/refresh/").json()

    assert [m["id"] for m in provider_in(body, "openai")["models"]] == ["big"]


def test_a_refresh_that_fails_changes_nothing(admin_client, listing):
    listing.side_effect = ModelListError("The provider listed no chat models for this key.")

    response = admin_client.post(BASE + "providers/groq/refresh/")

    assert response.status_code == 400
    body = admin_client.get(BASE).json()
    assert len(provider_in(body, "groq")["models"]) == 2
    assert body["settings"]["chat_model"] == TEST_DEFAULT_MODEL


@pytest.mark.parametrize(
    "body",
    [
        {"provider": "openai", "api_key": 123},
        {"provider": "openai", "api_key": ["x"]},
        {"provider": ["openai"], "api_key": "k"},
        {"provider": {"a": 1}, "api_key": "k"},
        ["openai"],
    ],
)
def test_adding_with_values_of_the_wrong_type_is_refused(admin_client, listing, body):
    response = admin_client.post(BASE + "providers/", body, format="json")

    assert response.status_code == 400
    assert not ModelProvider.objects.filter(provider="openai").exists()


@pytest.mark.parametrize(
    "body",
    [
        {"api_key": 123},
        {"enabled_models": [123]},
        {"enabled_models": "test-model-large"},
        {"add_models": [["x"]]},
        {"remove_models": [None]},
        ["enabled_models"],
    ],
)
def test_changing_with_values_of_the_wrong_type_is_refused(admin_client, listing, body):
    before = provider_in(admin_client.get(BASE).json(), "groq")

    response = admin_client.patch(BASE + "providers/groq/", body, format="json")

    assert response.status_code == 400
    assert provider_in(admin_client.get(BASE).json(), "groq") == before


def test_adding_a_model_that_is_there_but_disabled_enables_it(admin_client, listing):
    add_openai(admin_client)

    body = admin_client.patch(
        BASE + "providers/openai/", {"add_models": ["small"]}, format="json"
    ).json()

    small = next(m for m in provider_in(body, "openai")["models"] if m["id"] == "small")
    assert small["enabled"] is True and small["custom"] is False


def test_a_new_key_and_enabled_models_in_one_request_are_both_applied(admin_client, listing):
    add_openai(admin_client)
    other_key = SAVED_KEY[::-1]

    body = admin_client.patch(
        BASE + "providers/openai/",
        {"api_key": other_key, "enabled_models": ["small"]},
        format="json",
    ).json()

    openai = provider_in(body, "openai")
    assert ModelProvider.objects.get(provider="openai").api_key == other_key
    assert [m["id"] for m in openai["models"] if m["enabled"]] == ["small"]


def test_a_provider_added_meanwhile_by_someone_else_is_a_conflict(admin_client, listing):
    def added_meanwhile(*_args):
        ModelProvider.objects.create(provider="openai", api_key=SAVED_KEY)
        return LISTED

    listing.side_effect = added_meanwhile

    response = admin_client.post(
        BASE + "providers/", {"provider": "openai", "api_key": SAVED_KEY}, format="json"
    )

    assert response.status_code == 409


def test_a_change_made_while_the_provider_was_asked_is_not_overwritten(admin_client, listing):
    """A refresh is slow; enabling a model in another tab meanwhile must survive."""
    add_openai(admin_client)

    def enabled_meanwhile(*_args):
        row = ModelProvider.objects.get(provider="openai")
        row.available_models = [{**m, "enabled": True} for m in row.available_models]
        row.save()
        return LISTED

    listing.side_effect = enabled_meanwhile

    body = admin_client.post(BASE + "providers/openai/refresh/").json()

    assert all(m["enabled"] for m in provider_in(body, "openai")["models"])


def test_removing_a_provider_clears_the_defaults_that_used_it(admin_client, listing):
    response = admin_client.delete(BASE + "providers/groq/")

    assert response.status_code == 200
    body = response.json()
    assert body["providers"] == []
    assert body["settings"]["chat_model"] == ""
    assert body["default_model"] is None


def test_disabling_the_default_model_moves_the_default(admin_client):
    body = admin_client.patch(
        BASE + "providers/groq/", {"enabled_models": ["test-model-small"]}, format="json"
    ).json()

    assert body["settings"]["chat_model"] == ""
    assert body["default_model"] == TEST_OTHER_MODEL


@pytest.mark.parametrize("method", ["patch", "delete"])
def test_a_provider_that_was_not_added_is_not_found(admin_client, method):
    assert (
        getattr(admin_client, method)(BASE + "providers/openai/", {}, format="json").status_code
        == 404
    )
    assert admin_client.post(BASE + "providers/openai/refresh/").status_code == 404


# ── Default models ──────────────────────────────────────────────────


def test_the_admin_sets_the_chat_and_background_models(admin_client):
    response = admin_client.put(
        BASE + "settings/",
        {"chat_model": TEST_OTHER_MODEL, "background_model": TEST_DEFAULT_MODEL},
        format="json",
    )

    assert response.status_code == 200
    assert llm.default_chat_ref() == TEST_OTHER_MODEL
    assert llm.background_ref("title") == TEST_DEFAULT_MODEL


def test_the_admin_sets_a_model_for_each_background_job(admin_client):
    admin_client.put(
        BASE + "settings/",
        {"background_mode": "per_job", "summary_model": TEST_OTHER_MODEL, "title_model": ""},
        format="json",
    )

    assert llm.background_ref("summary") == TEST_OTHER_MODEL
    assert llm.background_ref("title") == TEST_DEFAULT_MODEL  # falls back to the chat model


@pytest.mark.parametrize(
    "body",
    [
        {"chat_model": "groq:not-enabled"},
        {"title_model": "nonsense"},
        {"background_mode": "sometimes"},
        {"chat_model": 5},
    ],
)
def test_a_default_must_be_an_enabled_model(admin_client, body):
    response = admin_client.put(BASE + "settings/", body, format="json")

    assert response.status_code == 400
    assert ModelSettings.objects.get().chat_model == TEST_DEFAULT_MODEL

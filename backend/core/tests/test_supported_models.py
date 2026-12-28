"""Which chat models are used is decided by an admin, not by the code.

`core/services/llm.py` reads the providers, enabled models and defaults an
admin saved, and builds chat models from them. No request leaves the process:
the model factory is replaced by a test double.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from conftest import TEST_DEFAULT_MODEL, TEST_MODELS, TEST_OTHER_MODEL
from core.models import ModelProvider, ModelSettings
from core.services import llm

BACKEND = Path(__file__).resolve().parents[2]
FRONTEND = BACKEND.parent / "frontend" / "src"

# Words that only appear in a model id. A match means a model was written
# into the code, where it would go stale when the provider retires it.
MODEL_ID = re.compile(
    r"gpt-oss|qwen[/-]?\d|llama-?\d|claude-|gemini-\d|mistral-(?:small|large)|grok-\d"
)
# The embedding model is still fixed in code; the upgrade migration names the
# models an existing installation was already using.
ALLOWED = {"model_config.py", "0009_model_providers.py"}

pytestmark = pytest.mark.django_db


@pytest.fixture
def factory(mocker):
    return mocker.patch("core.services.llm.init_chat_model")


def source_files(root: Path, suffixes: tuple[str, ...]):
    for path in root.rglob("*"):
        if path.suffix not in suffixes or not path.is_file():
            continue
        parts = set(path.parts)
        if parts & {"tests", "e2e", "node_modules", ".venv", "__pycache__"}:
            continue
        yield path


def test_no_backend_file_names_a_chat_model():
    offenders = [
        str(path.relative_to(BACKEND))
        for path in source_files(BACKEND / "core", (".py",))
        if path.name not in ALLOWED and MODEL_ID.search(path.read_text())
    ]

    assert offenders == [], "models are set up by an admin, not named in the code"


def test_no_frontend_file_names_a_chat_model():
    offenders = [
        str(path.relative_to(FRONTEND))
        for path in source_files(FRONTEND, (".ts", ".tsx"))
        if MODEL_ID.search(path.read_text())
    ]

    assert offenders == [], "the model picker lists what GET /api/models/ returns"


# ── What users can pick ─────────────────────────────────────────────


def test_enabled_models_are_listed_with_their_provider():
    models = llm.enabled_models()

    assert [model["id"] for model in models] == [TEST_DEFAULT_MODEL, TEST_OTHER_MODEL]
    assert models[0]["provider"] == "groq"
    assert models[0]["provider_label"] == "Groq"
    assert models[0]["model"] == TEST_MODELS[0]


def test_a_model_that_is_not_enabled_is_not_listed():
    row = ModelProvider.objects.get()
    row.available_models = [
        {"id": "kept", "enabled": True, "context_window": 131072, "max_output_tokens": 8192},
        {"id": "hidden", "enabled": False},
    ]
    row.save()

    models = llm.enabled_models()

    assert [model["model"] for model in models] == ["kept"]
    assert models[0]["context_window"] == 131072
    assert models[0]["max_output_tokens"] == 8192


def test_a_provider_without_a_key_offers_nothing(monkeypatch):
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    row = ModelProvider.objects.get()
    row.api_key = ""
    row.save()

    assert llm.enabled_models() == []
    assert llm.default_chat_ref() is None


def test_a_key_in_the_environment_is_used_when_none_is_saved(monkeypatch, factory):
    monkeypatch.setenv("GROQ_API_KEY", "key-from-env")
    row = ModelProvider.objects.get()
    row.api_key = ""
    row.save()

    llm.chat_model(TEST_DEFAULT_MODEL)

    assert factory.call_args.kwargs["api_key"] == "key-from-env"  # pragma: allowlist secret


def test_a_saved_key_wins_over_the_environment(monkeypatch, factory):
    monkeypatch.setenv("GROQ_API_KEY", "key-from-env")

    llm.chat_model(TEST_DEFAULT_MODEL)

    assert factory.call_args.kwargs["api_key"] == "test-key"  # pragma: allowlist secret


# ── Which model a request runs on ───────────────────────────────────


def test_a_request_runs_on_the_model_it_names_when_it_is_enabled():
    assert llm.resolve_chat_ref(TEST_OTHER_MODEL) == TEST_OTHER_MODEL
    assert llm.resolve_chat_ref(TEST_MODELS[1]) == TEST_OTHER_MODEL  # bare id


@pytest.mark.parametrize("requested", [None, "", "groq:not-enabled", "nonsense"])
def test_anything_else_runs_on_the_default_chat_model(requested):
    assert llm.resolve_chat_ref(requested) == TEST_DEFAULT_MODEL


def test_the_first_enabled_model_is_the_default_when_none_is_chosen():
    ModelSettings.objects.update(chat_model="")
    llm.clear_cache()

    assert llm.default_chat_ref() == TEST_DEFAULT_MODEL


def test_a_default_that_is_no_longer_enabled_is_not_used():
    ModelSettings.objects.update(chat_model="groq:removed-model")
    llm.clear_cache()

    assert llm.default_chat_ref() == TEST_DEFAULT_MODEL


@pytest.mark.no_models
def test_nothing_set_up_is_reported_clearly():
    assert llm.enabled_models() == []
    with pytest.raises(llm.ModelsNotConfigured, match="No model is set up"):
        llm.resolve_chat_ref(None)
    with pytest.raises(llm.ModelsNotConfigured):
        llm.background_ref("title")


# ── Background jobs ─────────────────────────────────────────────────


def test_background_jobs_use_the_chat_model_until_one_is_chosen():
    for job in llm.BACKGROUND_JOBS:
        assert llm.background_ref(job) == TEST_DEFAULT_MODEL


def test_one_background_model_serves_every_job():
    settings = ModelSettings.load()
    settings.background_model = TEST_OTHER_MODEL
    settings.save()

    for job in llm.BACKGROUND_JOBS:
        assert llm.background_ref(job) == TEST_OTHER_MODEL


def test_each_job_can_have_its_own_model():
    settings = ModelSettings.load()
    settings.background_mode = ModelSettings.BackgroundMode.PER_JOB
    settings.background_model = TEST_OTHER_MODEL  # ignored in this mode
    settings.summary_model = TEST_OTHER_MODEL
    settings.save()

    assert llm.background_ref("summary") == TEST_OTHER_MODEL
    assert llm.background_ref("title") == TEST_DEFAULT_MODEL  # none chosen
    assert llm.background_ref("memory") == TEST_DEFAULT_MODEL


def test_an_unknown_job_is_an_error():
    with pytest.raises(ValueError, match="Unknown background job"):
        llm.background_ref("translation")


# ── Building models ─────────────────────────────────────────────────


def test_a_model_is_built_from_its_reference(factory):
    llm.chat_model("groq:vendor/some-model", temperature=0.1, max_tokens=100)

    assert factory.call_args.args == ("vendor/some-model",)
    assert factory.call_args.kwargs == {
        "model_provider": "groq",
        "api_key": "test-key",  # pragma: allowlist secret
        "temperature": 0.1,
        "max_tokens": 100,
    }


def test_a_model_is_built_once_per_use(factory):
    first = llm.chat_model(TEST_DEFAULT_MODEL, max_tokens=100)
    again = llm.chat_model(TEST_DEFAULT_MODEL, max_tokens=100)
    other_settings = llm.chat_model(TEST_DEFAULT_MODEL, max_tokens=200)

    assert first is again
    assert factory.call_count == 2
    assert other_settings is factory.return_value


def test_something_made_from_a_model_is_reused_too(factory):
    bound = object()

    first = llm.chat_model(TEST_DEFAULT_MODEL, variant="tools", derive=lambda model: bound)
    again = llm.chat_model(TEST_DEFAULT_MODEL, variant="tools", derive=lambda model: object())

    assert first is bound and again is bound
    assert llm.chat_model(TEST_DEFAULT_MODEL) is factory.return_value


def test_changing_the_key_rebuilds_the_model(factory):
    llm.chat_model(TEST_DEFAULT_MODEL)
    row = ModelProvider.objects.get()
    row.api_key = "new-key"  # pragma: allowlist secret
    row.save()

    llm.chat_model(TEST_DEFAULT_MODEL)

    assert factory.call_count == 2
    assert factory.call_args.kwargs["api_key"] == "new-key"  # pragma: allowlist secret


def test_the_key_is_not_kept_in_the_cache_or_shown_when_logged(factory):
    llm.chat_model(TEST_DEFAULT_MODEL)

    assert "test-key" not in repr(list(llm._built))
    assert "test-key" not in repr(llm._current())


def test_a_read_that_started_before_a_change_is_not_kept(mocker):
    """Otherwise a thread could put the old settings back after they changed."""
    real_read = llm._read_snapshot

    def read_then_change():
        stale = real_read()
        ModelSettings.objects.update(chat_model=TEST_OTHER_MODEL)
        llm.clear_cache()  # the settings change while the read is in flight
        return stale

    mocker.patch("core.services.llm._read_snapshot", side_effect=read_then_change)
    llm._current()
    mocker.stopall()

    assert llm.default_chat_ref() == TEST_OTHER_MODEL


def test_saving_settings_takes_effect_at_once():
    assert llm.default_chat_ref() == TEST_DEFAULT_MODEL  # now cached

    settings = ModelSettings.load()
    settings.chat_model = TEST_OTHER_MODEL
    settings.save()

    assert llm.default_chat_ref() == TEST_OTHER_MODEL


def test_a_provider_that_is_not_installed_cannot_be_used(factory):
    with pytest.raises(llm.ModelsNotConfigured, match="not available"):
        llm.chat_model("made-up-provider:model")
    factory.assert_not_called()


@pytest.mark.parametrize("ref", ["", "no-separator", ":model", "provider:"])
def test_a_malformed_reference_is_an_error(ref):
    with pytest.raises(ValueError, match="Not a model reference"):
        llm.split_ref(ref)


def test_every_listed_provider_is_installed_and_builds_a_model():
    """The real factory, with a made-up key: building a model sends nothing."""
    assert set(llm.installed_providers()) == set(llm.PROVIDERS)
    for provider in llm.PROVIDERS:
        model = llm.build_chat_model(
            provider,
            "some-model",
            "made-up-key",
            temperature=0.1,
            max_tokens=100,
            timeout=60,
            max_retries=3,
            disable_streaming=True,
        )
        assert model is not None, provider


# ── The agents ──────────────────────────────────────────────────────


def test_each_agent_builds_its_models_from_the_request(factory):
    from core import sql_agent
    from core.services import schema_graph, schema_graph_hybrid

    sql_agent._llm_with_tools(TEST_OTHER_MODEL)
    schema_graph._agent_llm(TEST_OTHER_MODEL)
    schema_graph._generators_for(TEST_OTHER_MODEL)
    schema_graph_hybrid._bundle_for(TEST_OTHER_MODEL)

    assert {call.args for call in factory.call_args_list} == {(TEST_MODELS[1],)}
    for call in factory.call_args_list:
        # Every agent model has a timeout, retries and a bounded answer size.
        assert call.kwargs["timeout"] == 60
        assert call.kwargs["max_retries"] == 3
        assert call.kwargs["temperature"] == 0.1
        assert 0 < call.kwargs["max_tokens"] <= 4096


def test_models_that_call_tools_or_return_structures_do_not_stream(factory):
    """Streaming a large tool call fails to parse with some providers."""
    from core.services import schema_graph, schema_graph_hybrid

    schema_graph._agent_llm(TEST_DEFAULT_MODEL)
    schema_graph._generators_for(TEST_DEFAULT_MODEL)
    assert all(call.kwargs.get("disable_streaming") is True for call in factory.call_args_list)

    factory.reset_mock()
    schema_graph_hybrid._bundle_for(TEST_DEFAULT_MODEL)
    streaming = [
        call for call in factory.call_args_list if not call.kwargs.get("disable_streaming")
    ]
    assert len(factory.call_args_list) == 4
    assert len(streaming) == 1  # only the plain-text reply streams


def test_every_summariser_uses_the_summary_model(factory):
    from core import sql_agent
    from core.services import schema_graph, schema_graph_hybrid

    settings = ModelSettings.load()
    settings.background_mode = ModelSettings.BackgroundMode.PER_JOB
    settings.summary_model = TEST_OTHER_MODEL
    settings.save()

    for module in (sql_agent, schema_graph, schema_graph_hybrid):
        module._summarizer_llm()

    assert {call.args for call in factory.call_args_list} == {(TEST_MODELS[1],)}


# ── GET /api/models/ ────────────────────────────────────────────────


def test_the_model_list_route_needs_sign_in(api_client):
    assert api_client.get("/api/models/").status_code == 401


def test_the_model_list_route_returns_models_and_default(authed_client):
    body = authed_client.get("/api/models/").json()

    assert [model["id"] for model in body["models"]] == [TEST_DEFAULT_MODEL, TEST_OTHER_MODEL]
    assert body["default"] == TEST_DEFAULT_MODEL
    assert set(body) == {"models", "default"}
    for model in body["models"]:
        assert set(model) == {
            "id",
            "model",
            "name",
            "provider",
            "provider_label",
            "context_window",
            "max_output_tokens",
        }


@pytest.mark.no_models
def test_the_model_list_route_is_empty_when_nothing_is_set_up(authed_client):
    assert authed_client.get("/api/models/").json() == {"models": [], "default": None}


# ── Upgrading an installation ───────────────────────────────────────


def _run_upgrade_step():
    import importlib

    from django.apps import apps

    migration = importlib.import_module("core.migrations.0009_model_providers")
    migration.keep_models_of_an_upgraded_installation(apps, None)
    llm.clear_cache()
    return migration


@pytest.mark.no_models
def test_a_new_installation_starts_with_nothing_set_up(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "key-from-env")

    _run_upgrade_step()

    assert not ModelProvider.objects.exists()


@pytest.mark.no_models
def test_an_upgraded_installation_keeps_the_models_it_was_using(monkeypatch, user):
    monkeypatch.setenv("GROQ_API_KEY", "key-from-env")

    migration = _run_upgrade_step()

    row = ModelProvider.objects.get()
    assert row.provider == "groq" and row.api_key == ""
    assert [m["id"] for m in row.available_models] == migration.LEGACY_AGENT_MODELS
    assert llm.default_chat_ref() == f"groq:{migration.LEGACY_AGENT_MODELS[0]}"
    assert llm.background_ref("summary") == f"groq:{migration.LEGACY_SUMMARY_MODEL}"
    assert llm.background_ref("title") == llm.default_chat_ref()


@pytest.mark.no_models
def test_the_upgrade_step_does_nothing_without_a_groq_key(monkeypatch, user):
    monkeypatch.delenv("GROQ_API_KEY", raising=False)

    _run_upgrade_step()

    assert not ModelProvider.objects.exists()


def test_the_upgrade_step_leaves_an_existing_setup_alone(monkeypatch, user):
    monkeypatch.setenv("GROQ_API_KEY", "key-from-env")

    _run_upgrade_step()

    assert ModelProvider.objects.get().api_key == "test-key"  # pragma: allowlist secret
    assert llm.default_chat_ref() == TEST_DEFAULT_MODEL


# ── Reading a reply ─────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("content", "text"),
    [
        ("plain", "plain"),
        ("", ""),
        (None, ""),
        ([{"type": "text", "text": "ok", "extras": {"signature": "x"}}], "ok"),
        (
            [
                {"type": "text", "text": "Here "},
                {"type": "tool_use", "id": "t1", "name": "run", "input": {}},
                {"type": "reasoning", "reasoning": "thinking"},
                "you go",
            ],
            "Here you go",
        ),
    ],
)
def test_the_text_of_a_reply_is_read_from_any_provider_shape(content, text):
    from langchain_core.messages import AIMessage

    assert llm.text_of(content) == text
    if content is not None:
        assert llm.text_of(AIMessage(content=content)) == text

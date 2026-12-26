"""Chat title generation: model configuration and failure fallback.

The Groq client is replaced by a test double; no request leaves the process.
"""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from core import utils


@pytest.fixture(autouse=True)
def reset_title_model():
    """The title model is cached at module level; clear it around each test."""
    utils._title_llm = None
    utils._project_title_llm = None
    yield
    utils._title_llm = None
    utils._project_title_llm = None


@pytest.fixture
def fake_groq(mocker):
    """Stand-in for ChatGroq that records how it was constructed."""
    return mocker.patch("core.utils.ChatGroq")


def test_title_model_is_one_the_agents_use(fake_groq):
    from core import sql_agent

    utils._get_title_model()

    kwargs = fake_groq.call_args.kwargs
    assert kwargs["model"] == utils.TITLE_MODEL
    # A model that only the title path uses can be retired by the provider
    # without anyone noticing, because title failures are swallowed.
    assert utils.TITLE_MODEL in sql_agent.SUPPORTED_MODELS


def test_title_budget_leaves_room_for_reasoning(fake_groq):
    utils._get_title_model()

    kwargs = fake_groq.call_args.kwargs
    assert kwargs["max_tokens"] >= 300
    assert kwargs["reasoning_effort"] == "low"


def test_generate_chat_title_returns_model_title(fake_groq):
    structured = fake_groq.return_value.with_structured_output.return_value
    structured.invoke.return_value = utils.ChatTitleSchema(title="Movies vs TV Shows")

    assert utils.generate_chat_title("How many movies vs TV shows?") == "Movies vs TV Shows"


def test_generate_chat_title_falls_back_when_model_fails(fake_groq):
    structured = fake_groq.return_value.with_structured_output.return_value
    structured.invoke.side_effect = RuntimeError("model_not_found")

    assert utils.generate_chat_title("anything") == "New Chat"


def test_title_model_is_built_once(fake_groq):
    fake_groq.return_value.with_structured_output.return_value = MagicMock()

    utils._get_title_model()
    utils._get_title_model()

    assert fake_groq.call_count == 1


def test_project_title_uses_the_same_model_as_chat_titles(fake_groq):
    utils._get_project_title_model()

    assert fake_groq.call_args.kwargs["model"] == utils.TITLE_MODEL


def test_generate_project_title_returns_name_and_description(fake_groq):
    structured = fake_groq.return_value.with_structured_output.return_value
    structured.invoke.return_value = utils.ProjectTitleSchema(
        name=" Blog Platform ", description=" Posts and comments. "
    )

    assert utils.generate_project_title("{}") == ("Blog Platform", "Posts and comments.")
    assert "{}" in structured.invoke.call_args.args[0]


def test_generate_project_title_returns_none_when_model_fails(fake_groq):
    structured = fake_groq.return_value.with_structured_output.return_value
    structured.invoke.side_effect = RuntimeError("model_not_found")

    assert utils.generate_project_title("{}") is None


@pytest.mark.django_db
def test_saving_a_schema_project_names_it_from_its_schema(fake_groq, user):
    from core.models import SchemaProject

    structured = fake_groq.return_value.with_structured_output.return_value
    structured.invoke.return_value = utils.ProjectTitleSchema(
        name="Blog Platform", description="Posts and comments."
    )

    project = SchemaProject.objects.create(user=user, schema_json='{"tables": []}')

    assert (project.name, project.description) == ("Blog Platform", "Posts and comments.")


@pytest.mark.django_db
def test_a_schema_project_still_saves_when_the_title_model_fails(fake_groq, user):
    from core.models import DEFAULT_PROJECT_NAME, SchemaProject

    structured = fake_groq.return_value.with_structured_output.return_value
    structured.invoke.side_effect = RuntimeError("model_not_found")

    project = SchemaProject.objects.create(user=user, schema_json='{"tables": []}')

    assert project.pk is not None
    assert project.name == DEFAULT_PROJECT_NAME

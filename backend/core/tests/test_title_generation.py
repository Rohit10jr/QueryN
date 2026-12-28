"""Chat and project title generation: which model is used, and failure fallback.

The model is replaced by a test double; no request leaves the process.
"""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from conftest import TEST_DEFAULT_MODEL, TEST_MODELS, TEST_OTHER_MODEL
from core import utils
from core.models import ModelSettings

pytestmark = pytest.mark.django_db


@pytest.fixture
def fake_groq(mocker):
    """Stand-in for the model factory that records how a model was built."""
    return mocker.patch("core.services.llm.init_chat_model")


def test_titles_use_the_default_chat_model_when_no_background_model_is_set(fake_groq):
    utils._get_title_model()

    assert fake_groq.call_args.args == (TEST_MODELS[0],)
    assert fake_groq.call_args.kwargs["model_provider"] == "groq"


def test_titles_use_the_background_model_the_admin_chose(fake_groq):
    settings = ModelSettings.load()
    settings.background_model = TEST_OTHER_MODEL
    settings.save()

    utils._get_title_model()

    assert fake_groq.call_args.args == (TEST_MODELS[1],)


def test_titles_use_their_own_model_when_set_per_job(fake_groq):
    settings = ModelSettings.load()
    settings.background_mode = ModelSettings.BackgroundMode.PER_JOB
    settings.title_model = TEST_OTHER_MODEL
    settings.summary_model = TEST_DEFAULT_MODEL
    settings.save()

    utils._get_title_model()

    assert fake_groq.call_args.args == (TEST_MODELS[1],)


def test_title_budget_leaves_room_for_reasoning(fake_groq):
    utils._get_title_model()

    assert fake_groq.call_args.kwargs["max_tokens"] >= 300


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
    utils._get_title_model()
    chat_title_model = fake_groq.call_args.args

    utils._get_project_title_model()

    assert fake_groq.call_args.args == chat_title_model


@pytest.mark.no_models
def test_a_title_falls_back_when_no_model_is_set_up(fake_groq):
    assert utils.generate_chat_title("anything") == "New Chat"
    assert utils.generate_project_title("{}") is None
    fake_groq.assert_not_called()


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


def test_saving_a_schema_project_names_it_from_its_schema(fake_groq, user):
    from core.models import SchemaProject

    structured = fake_groq.return_value.with_structured_output.return_value
    structured.invoke.return_value = utils.ProjectTitleSchema(
        name="Blog Platform", description="Posts and comments."
    )

    project = SchemaProject.objects.create(user=user, schema_json='{"tables": []}')

    assert (project.name, project.description) == ("Blog Platform", "Posts and comments.")


def test_a_schema_project_still_saves_when_the_title_model_fails(fake_groq, user):
    from core.models import DEFAULT_PROJECT_NAME, SchemaProject

    structured = fake_groq.return_value.with_structured_output.return_value
    structured.invoke.side_effect = RuntimeError("model_not_found")

    project = SchemaProject.objects.create(user=user, schema_json='{"tables": []}')

    assert project.pk is not None
    assert project.name == DEFAULT_PROJECT_NAME

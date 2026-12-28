"""Reading each provider's "list models" answer.

`httpx.get` is replaced by a test double that returns a canned answer, shaped
like the provider's. The Groq and Google shapes were copied from real answers.
"""

from __future__ import annotations

import httpx
import pytest

from core.services import model_listing
from core.services.model_listing import ModelListError

KEY = "made-up-key"  # pragma: allowlist secret


@pytest.fixture
def answer(mocker):
    """Make the next request return this status and JSON body."""

    def set_answer(body, status=200):
        response = httpx.Response(status, json=body, request=httpx.Request("GET", "https://x"))
        return mocker.patch("core.services.model_listing.httpx.get", return_value=response)

    return set_answer


def test_groq_lists_text_models_with_their_limits(answer):
    request = answer(
        {
            "data": [
                {
                    "id": "vendor/chat-large",
                    "active": True,
                    "context_window": 131072,
                    "max_completion_tokens": 65536,
                    "output_modalities": ["text"],
                },
                {"id": "whisper-large-v3", "active": True, "output_modalities": ["transcription"]},
                {"id": "vendor/prompt-guard", "active": True, "context_window": 512},
                {"id": "vendor/retired", "active": False, "output_modalities": ["text"]},
            ]
        }
    )

    models = model_listing.list_models("groq", KEY)

    assert models == [
        {
            "id": "vendor/chat-large",
            "name": "vendor/chat-large",
            "context_window": 131072,
            "max_output_tokens": 65536,
        }
    ]
    assert request.call_args.kwargs["headers"] == {"Authorization": f"Bearer {KEY}"}


def test_google_lists_generation_models_and_keeps_embeddings_apart(answer):
    body = {
        "models": [
            {
                "name": "models/gem-pro",
                "displayName": "Gem Pro",
                "inputTokenLimit": 1048576,
                "outputTokenLimit": 65536,
                "supportedGenerationMethods": ["generateContent", "countTokens"],
            },
            {
                "name": "models/gem-embedding-001",
                "displayName": "Gem Embedding",
                "inputTokenLimit": 2048,
                "supportedGenerationMethods": ["embedContent"],
            },
            {
                "name": "models/gem-flash-tts",
                "supportedGenerationMethods": ["generateContent"],
            },
        ]
    }
    request = answer(body)

    assert model_listing.list_models("google_genai", KEY) == [
        {"id": "gem-pro", "name": "Gem Pro", "context_window": 1048576, "max_output_tokens": 65536}
    ]
    assert [m["id"] for m in model_listing.list_embedding_models("google_genai", KEY)] == [
        "gem-embedding-001"
    ]
    # The key travels in a header, never in the URL.
    assert request.call_args.kwargs["headers"] == {"x-goog-api-key": KEY}
    assert KEY not in str(request.call_args.args)


def test_anthropic_lists_models_with_names(answer):
    request = answer(
        {"data": [{"id": "model-a", "display_name": "Model A", "max_input_tokens": 200000}]}
    )

    assert model_listing.list_models("anthropic", KEY) == [
        {"id": "model-a", "name": "Model A", "context_window": 200000, "max_output_tokens": None}
    ]
    assert request.call_args.kwargs["headers"]["x-api-key"] == KEY


@pytest.mark.parametrize("provider", ["openai", "deepseek", "xai"])
def test_openai_style_lists_have_no_limits_and_skip_non_chat_models(answer, provider):
    answer(
        {"data": [{"id": "chat-1"}, {"id": "text-embedding-3"}, {"id": "tts-1"}, {"id": "b-chat"}]}
    )

    assert model_listing.list_models(provider, KEY) == [
        {"id": "b-chat", "name": "b-chat", "context_window": None, "max_output_tokens": None},
        {"id": "chat-1", "name": "chat-1", "context_window": None, "max_output_tokens": None},
    ]


def test_mistral_skips_models_that_cannot_chat(answer):
    answer(
        {
            "data": [
                {
                    "id": "m-large",
                    "max_context_length": 128000,
                    "capabilities": {"completion_chat": True},
                },
                {"id": "m-ocr", "capabilities": {"completion_chat": False}},
            ]
        }
    )

    assert [m["id"] for m in model_listing.list_models("mistralai", KEY)] == ["m-large"]


def test_a_rejected_key_is_reported_as_such(answer):
    answer({"error": {"message": f"Invalid API Key {KEY}"}}, status=401)

    with pytest.raises(ModelListError) as error:
        model_listing.list_models("groq", KEY)

    assert error.value.invalid_key is True
    assert KEY not in str(error.value)  # the provider's text is not passed on


def test_googles_400_for_a_wrong_key_is_a_rejected_key(answer):
    answer(
        {"error": {"status": "INVALID_ARGUMENT", "details": [{"reason": "API_KEY_INVALID"}]}},
        status=400,
    )

    with pytest.raises(ModelListError) as error:
        model_listing.list_models("google_genai", KEY)

    assert error.value.invalid_key is True


@pytest.mark.parametrize("status", [400, 403])
def test_a_refusal_that_is_not_about_the_key_does_not_blame_the_key(answer, status):
    """A restricted key or a region block also answers 403; the key may be fine."""
    answer({"error": {"message": f"Not allowed for {KEY}"}}, status=status)

    with pytest.raises(ModelListError) as error:
        model_listing.list_models("openai", KEY)

    assert error.value.invalid_key is False
    assert KEY not in str(error.value)


def test_an_empty_list_is_an_error_not_a_key_without_models(answer):
    answer({})

    with pytest.raises(ModelListError, match="no chat models"):
        model_listing.list_models("openai", KEY)


def test_a_key_with_characters_a_header_cannot_carry_is_refused_unsent(answer):
    with pytest.raises(ModelListError) as error:
        model_listing.list_models("openai", "\u201csk-pasted-with-a-quote")

    assert error.value.invalid_key is True


@pytest.mark.parametrize(
    "model_id", ["gpt-3.5-turbo-instruct", "babbage-002", "grok-imagine-video"]
)
def test_models_that_are_not_for_chat_are_left_out(answer, model_id):
    answer({"data": [{"id": model_id}, {"id": "chat-model"}]})

    assert [m["id"] for m in model_listing.list_models("openai", KEY)] == ["chat-model"]


def test_a_provider_failure_is_not_blamed_on_the_key(answer):
    answer({"error": "down"}, status=503)

    with pytest.raises(ModelListError, match="503") as error:
        model_listing.list_models("groq", KEY)

    assert error.value.invalid_key is False


def test_an_unreachable_provider_is_reported_without_the_key(mocker):
    mocker.patch(
        "core.services.model_listing.httpx.get",
        side_effect=httpx.ConnectError(f"cannot connect with {KEY}"),
    )

    with pytest.raises(ModelListError, match="could not be reached") as error:
        model_listing.list_models("groq", KEY)

    assert KEY not in str(error.value)


def test_an_answer_of_the_wrong_shape_is_reported(answer):
    answer({"data": "not a list"})

    with pytest.raises(ModelListError, match="could not be read"):
        model_listing.list_models("groq", KEY)


def test_no_key_and_unknown_providers_are_refused_without_a_request(mocker):
    request = mocker.patch("core.services.model_listing.httpx.get")

    with pytest.raises(ModelListError):
        model_listing.list_models("groq", "")
    with pytest.raises(ModelListError, match="cannot be listed"):
        model_listing.list_models("made-up", KEY)
    with pytest.raises(ModelListError):
        model_listing.list_embedding_models("groq", KEY)

    request.assert_not_called()
    assert model_listing.can_list("groq") and not model_listing.can_list("made-up")

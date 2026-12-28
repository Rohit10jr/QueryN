"""Unit tests for the error classifier.

No DB or HTTP — pure function tests. Verifies that known exception classes map
to stable, frontend-visible codes with the expected retry semantics.
"""

from unittest.mock import MagicMock

import pytest

from core.errors import ErrorInfo, classify_error


def test_unknown_exception_is_internal() -> None:
    info = classify_error(RuntimeError("boom"))
    assert info.code == "INTERNAL"
    assert info.retryable is False
    assert info.http_status == 500


def test_pydantic_validation_error_is_schema() -> None:
    import pydantic

    class Model(pydantic.BaseModel):
        x: int

    try:
        Model(x="not-an-int")
    except pydantic.ValidationError as e:
        info = classify_error(e)
        assert info.code == "SCHEMA"
        assert info.retryable is True


def test_groq_rate_limit_extracts_retry_after_ms() -> None:
    """RateLimitError with retry-after-ms header → retry_after_seconds populated."""
    import groq

    fake_response = MagicMock()
    fake_response.headers = {"retry-after-ms": "12500"}
    err = groq.RateLimitError(message="rate limited", response=fake_response, body={})

    info = classify_error(err)
    assert info.code == "RATE_LIMIT"
    assert info.retryable is True
    assert info.retry_after_seconds == 12.5
    assert info.http_status == 429


def test_groq_bad_request_with_context_keyword_is_context_overflow() -> None:
    """BadRequestError whose message mentions 'context' → CONTEXT_OVERFLOW."""
    import groq

    fake_response = MagicMock()
    fake_response.headers = {}
    err = groq.BadRequestError(
        message="The conversation context is too long.",
        response=fake_response,
        body={},
    )

    info = classify_error(err)
    assert info.code == "CONTEXT_OVERFLOW"
    assert info.retryable is False


def test_error_info_to_sse_includes_run_id_and_node() -> None:
    """The SSE serializer attaches run_id + node to the payload."""
    info = ErrorInfo(
        code="RATE_LIMIT",
        message="busy",
        retryable=True,
        retry_after_seconds=5.0,
        http_status=429,
    )
    payload = info.to_sse(run_id="abc123", node="agent")

    assert payload == {
        "type": "error",
        "code": "RATE_LIMIT",
        "message": "busy",
        "retryable": True,
        "retry_after_seconds": 5.0,
        "run_id": "abc123",
        "node": "agent",
    }


# ── Providers other than Groq ───────────────────────────────────────
# Each SDK has its own exception classes; they are classified by HTTP status
# and class name. These stand-ins have the module and shape of the real ones.


def provider_error(module: str, name: str, *, status=None, text="boom", attr="status_code"):
    cls = type(name, (Exception,), {"__module__": module})
    error = cls(text)
    if status is not None:
        setattr(error, attr, status)
    return error


@pytest.mark.parametrize(
    ("error", "code", "retryable"),
    [
        (provider_error("openai", "RateLimitError", status=429), "RATE_LIMIT", True),
        (provider_error("anthropic", "RateLimitError", status=429), "RATE_LIMIT", True),
        (
            provider_error(
                "google.api_core.exceptions", "ResourceExhausted", status=429, attr="code"
            ),
            "RATE_LIMIT",
            True,
        ),
        (provider_error("openai", "AuthenticationError", status=401), "AUTH", False),
        (provider_error("anthropic", "PermissionDeniedError", status=403), "AUTH", False),
        (provider_error("openai", "APITimeoutError"), "PROVIDER_TIMEOUT", True),
        (provider_error("anthropic", "APIConnectionError"), "PROVIDER_NETWORK", True),
        (provider_error("openai", "BadRequestError", status=400), "BAD_REQUEST", False),
        (
            provider_error("openai", "BadRequestError", status=400, text="maximum context length"),
            "CONTEXT_OVERFLOW",
            False,
        ),
        (provider_error("openai", "NotFoundError", status=404), "BAD_REQUEST", False),
        (provider_error("anthropic", "InternalServerError", status=500), "PROVIDER_DOWN", True),
        (provider_error("anthropic", "OverloadedError", status=529), "PROVIDER_DOWN", True),
        (provider_error("mistralai.models", "SDKError", status=503), "PROVIDER_DOWN", True),
    ],
)
def test_errors_from_other_providers_are_classified(error, code, retryable):
    info = classify_error(error)

    assert (info.code, info.retryable) == (code, retryable)


def test_an_error_from_elsewhere_with_a_status_is_not_taken_for_a_provider_error():
    info = classify_error(provider_error("some_library", "RateLimitError", status=429))

    assert info.code == "INTERNAL"


def test_a_missing_model_setup_is_reported_with_its_own_message():
    from core.services.llm import ModelsNotConfigured

    info = classify_error(ModelsNotConfigured())

    assert info.code == "MODEL_NOT_SET_UP"
    assert "No model is set up" in info.message
    assert info.http_status == 503


def test_a_provider_error_hidden_behind_another_error_is_still_classified():
    """A library that fails while handling the provider's error must not hide it."""
    try:
        try:
            raise provider_error("google.genai.errors", "ServerError", status=503, attr="code")
        except Exception:
            raise TypeError("'Response' object is not subscriptable")
    except TypeError as hidden:
        info = classify_error(hidden)

    assert (info.code, info.retryable) == ("PROVIDER_DOWN", True)


def test_an_unrelated_chained_error_stays_internal():
    try:
        try:
            raise KeyError("x")
        except KeyError:
            raise TypeError("y")
    except TypeError as error:
        assert classify_error(error).code == "INTERNAL"


def test_a_cause_hidden_on_purpose_is_not_reported():
    """`raise ... from None` says the earlier error is not the reason."""
    try:
        try:
            raise provider_error("openai", "RateLimitError", status=429)
        except Exception:
            raise ValueError("unrelated") from None
    except ValueError as e:
        error = e

    assert classify_error(error).code == "INTERNAL"

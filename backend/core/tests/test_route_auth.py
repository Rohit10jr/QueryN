"""Every API route must require sign-in unless it is deliberately public.

A view that sets `permission_classes = [AllowAny]` is open to anyone who finds
its URL, and an agent view opened that way spends the deployment's LLM quota.
This test walks the URL table, so a new route is covered without being listed.
"""

from __future__ import annotations

import re
import uuid

import pytest
from rest_framework.test import APIClient

from core.urls import urlpatterns

# Routes that must work without a session: signing in, creating an account,
# following an emailed link, and the host's health probe.
PUBLIC_ROUTES = {
    "token_obtain_pair",
    "token_refresh",
    "token_verify",
    "signup",
    "email_verify",
    "resend_verification",
    "password_reset",
    "password_reset_validate",
    "password_reset_confirm",
    "healthz",
}

_SAMPLE = {"uuid": str(uuid.uuid4()), "str": "x", "slug": "x", "int": "1"}


def _concrete_path(route: str) -> str:
    """Fill a route's parameters with sample values, e.g. `<uuid:id>` -> a UUID."""
    filled = re.sub(r"<(?:(\w+):)?\w+>", lambda m: _SAMPLE[m.group(1) or "str"], route)
    return f"/api/{filled}"


PROTECTED = [pattern for pattern in urlpatterns if (pattern.name or "") not in PUBLIC_ROUTES]


def test_public_routes_exist():
    """A renamed public route must be renamed here too, not silently dropped."""
    names = {pattern.name for pattern in urlpatterns}
    assert PUBLIC_ROUTES <= names


@pytest.mark.django_db
@pytest.mark.parametrize("pattern", PROTECTED, ids=lambda p: str(p.pattern))
def test_route_rejects_anonymous_requests(pattern, api_client: APIClient):
    path = _concrete_path(str(pattern.pattern))
    for method in ("get", "post"):
        response = getattr(api_client, method)(path)
        assert response.status_code == 401, f"{method.upper()} {path}"

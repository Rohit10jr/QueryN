"""Verification and password-reset emails must not leak their tokens.

The token in the emailed link is the only proof of address ownership, so it
may appear in the message itself and nowhere else — not on stdout/stderr,
which end up in the server log.
"""

from __future__ import annotations

import re

import pytest

from core.services.email import send_password_reset_email, send_verification_email

TOKEN_RE = re.compile(r"token=([\w-]+)")


@pytest.mark.parametrize(
    ("send", "path"),
    [
        (send_verification_email, "/verify-email"),
        (send_password_reset_email, "/reset-password"),
    ],
)
def test_token_is_emailed_but_never_printed(send, path, user, mailoutbox, capsys):
    send(user)

    assert len(mailoutbox) == 1
    message = mailoutbox[0]
    assert message.to == [user.email]
    assert path in message.body
    token = TOKEN_RE.search(message.body).group(1)

    captured = capsys.readouterr()
    assert token not in captured.out
    assert token not in captured.err
    assert "token" not in captured.out

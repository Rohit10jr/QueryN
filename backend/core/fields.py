"""Encrypted storage for database connection strings (DSNs).

A DSN holds the password of a user's database. `EncryptedDSNField` stores it
encrypted and hands the plain value to the application, so code that uses
`connection.dsn` does not change.

Key: `DSN_ENCRYPTION_KEY`, a Fernet key (create one with `manage.py
encrypt_dsns --generate-key`). Several keys separated by commas are accepted:
the first encrypts, all of them decrypt, which allows replacing a key without
losing access to rows written with the old one.

Until a key is set, values are stored as plain text, exactly as before, so a
deploy without the key keeps working. Rows written before the key was set
stay readable and are encrypted by `manage.py encrypt_dsns`.

Encrypted values start with `ENCRYPTED_PREFIX`; that is how a stored value is
told apart from a plain one.

Losing the key makes every encrypted DSN unreadable. Back it up.
"""

from __future__ import annotations

from functools import lru_cache

from cryptography.fernet import Fernet, InvalidToken, MultiFernet
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.db import models
from django.utils.crypto import salted_hmac

ENCRYPTED_PREFIX = "fernet:"


class DSNDecryptionError(Exception):
    """A stored DSN is encrypted and no configured key can read it."""


@lru_cache(maxsize=4)
def _cipher_for(raw_keys: str) -> MultiFernet | None:
    keys = [k.strip() for k in raw_keys.split(",") if k.strip()]
    if not keys:
        return None
    try:
        return MultiFernet([Fernet(k) for k in keys])
    except ValueError as e:
        raise ImproperlyConfigured(
            "DSN_ENCRYPTION_KEY is not a valid Fernet key. "
            "Create one with: python manage.py encrypt_dsns --generate-key"
        ) from e


def _cipher() -> MultiFernet | None:
    return _cipher_for(getattr(settings, "DSN_ENCRYPTION_KEY", "") or "")


def encryption_enabled() -> bool:
    return _cipher() is not None


def is_encrypted(stored: str | None) -> bool:
    return bool(stored) and stored.startswith(ENCRYPTED_PREFIX)


def encrypt_dsn(plain: str) -> str:
    """The value to store: encrypted when a key is set, unchanged otherwise."""
    cipher = _cipher()
    if cipher is None or not plain or is_encrypted(plain):
        return plain
    return ENCRYPTED_PREFIX + cipher.encrypt(plain.encode()).decode()


def decrypt_dsn(stored: str) -> str:
    """The plain DSN for a stored value, which may be encrypted or plain."""
    if not is_encrypted(stored):
        return stored
    cipher = _cipher()
    if cipher is None:
        raise DSNDecryptionError(
            "A saved connection is encrypted but DSN_ENCRYPTION_KEY is not set."
        )
    try:
        return cipher.decrypt(stored[len(ENCRYPTED_PREFIX) :].encode()).decode()
    except InvalidToken as e:
        raise DSNDecryptionError(
            "A saved connection cannot be decrypted with the configured DSN_ENCRYPTION_KEY."
        ) from e


def dsn_fingerprint(plain: str) -> str:
    """A keyed fingerprint of a DSN, equal for equal DSNs.

    Encryption gives a different result each time, so two encrypted DSNs
    cannot be compared. "Has this user already added this database?" is
    answered by comparing fingerprints instead. It is keyed with SECRET_KEY so
    the fingerprint alone does not let someone test guessed passwords.
    """
    return salted_hmac("core.connection.dsn", plain, algorithm="sha256").hexdigest()


class EncryptedDSNField(models.TextField):
    """A text column that is encrypted in the database and plain in Python.

    Lookups on this field cannot match (see `dsn_fingerprint`); filter on the
    model's fingerprint column instead.
    """

    def from_db_value(self, value, expression, connection):
        return value if value is None else decrypt_dsn(value)

    def get_prep_value(self, value):
        value = super().get_prep_value(value)
        return value if value is None else encrypt_dsn(value)


class EncryptedTextField(EncryptedDSNField):
    """Any other secret kept the same way, such as a model provider's API key.

    It shares the key and the rules of `EncryptedDSNField`: encrypted when
    `DSN_ENCRYPTION_KEY` is set, plain text until then.
    """

"""Encrypt saved database connection strings that are still stored as plain text.

    python manage.py encrypt_dsns --generate-key   # print a new key and stop
    python manage.py encrypt_dsns --dry-run        # report what would change
    python manage.py encrypt_dsns                  # encrypt plain rows
    python manage.py encrypt_dsns --rotate         # re-encrypt every row with the first key

Set DSN_ENCRYPTION_KEY first. Safe to run more than once: rows that are
already encrypted are left alone unless --rotate is given. Each row is read
back and checked before the change is kept.
"""

from cryptography.fernet import Fernet
from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction

from core.fields import (
    decrypt_dsn,
    dsn_fingerprint,
    encrypt_dsn,
    encryption_enabled,
    is_encrypted,
)


class Command(BaseCommand):
    help = "Encrypt saved connection DSNs that are still stored as plain text."

    def add_arguments(self, parser):
        parser.add_argument("--generate-key", action="store_true", help="Print a new key and exit.")
        parser.add_argument(
            "--dry-run", action="store_true", help="Report what would change; change nothing."
        )
        parser.add_argument(
            "--rotate",
            action="store_true",
            help="Also re-encrypt rows that are already encrypted, using the first key.",
        )

    def handle(self, *args, **options):
        if options["generate_key"]:
            self.stdout.write(Fernet.generate_key().decode())
            return

        if not encryption_enabled():
            raise CommandError(
                "DSN_ENCRYPTION_KEY is not set. Create a key with --generate-key, "
                "set it in the environment, then run this again."
            )

        dry_run, rotate = options["dry_run"], options["rotate"]
        encrypted = rotated = unchanged = 0

        with transaction.atomic(), connection.cursor() as cursor:
            # Read the column as stored: the model would hand back plain text.
            cursor.execute("SELECT id, dsn FROM core_connection ORDER BY created_at FOR UPDATE")
            for connection_id, stored in cursor.fetchall():
                already = is_encrypted(stored)
                if already and not rotate:
                    unchanged += 1
                    continue

                plain = decrypt_dsn(stored)
                new_value = encrypt_dsn(plain)
                if decrypt_dsn(new_value) != plain:
                    raise CommandError(
                        f"Connection {connection_id} did not read back correctly; nothing changed."
                    )
                if not dry_run:
                    cursor.execute(
                        "UPDATE core_connection SET dsn = %s, dsn_hash = %s WHERE id = %s",
                        [new_value, dsn_fingerprint(plain), connection_id],
                    )
                if already:
                    rotated += 1
                else:
                    encrypted += 1

        verb = "Would encrypt" if dry_run else "Encrypted"
        self.stdout.write(f"{verb}: {encrypted}")
        if rotate:
            self.stdout.write(f"{'Would re-encrypt' if dry_run else 'Re-encrypted'}: {rotated}")
        self.stdout.write(f"Already encrypted, left alone: {unchanged}")
        if dry_run:
            self.stdout.write("Dry run: nothing was changed.")
        else:
            self.stdout.write(self.style.SUCCESS("Done."))

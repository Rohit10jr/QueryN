import core.fields
from django.conf import settings
from django.db import migrations, models


def fill_fingerprints(apps, schema_editor):
    """Give every existing connection the fingerprint of its DSN.

    Reads the column as stored, so it works whether a row is plain or already
    encrypted. Encrypting existing rows is not done here: that is the
    `encrypt_dsns` command, run once the key is set.
    """
    with schema_editor.connection.cursor() as cursor:
        cursor.execute("SELECT id, dsn FROM core_connection")
        rows = cursor.fetchall()
        for connection_id, stored in rows:
            fingerprint = core.fields.dsn_fingerprint(core.fields.decrypt_dsn(stored))
            cursor.execute(
                "UPDATE core_connection SET dsn_hash = %s WHERE id = %s",
                [fingerprint, connection_id],
            )


class Migration(migrations.Migration):
    dependencies = [
        ("core", "0007_conversationmessage"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AlterUniqueTogether(name="connection", unique_together=set()),
        migrations.AlterField(
            model_name="connection",
            name="dsn",
            field=core.fields.EncryptedDSNField(),
        ),
        migrations.AddField(
            model_name="connection",
            name="dsn_hash",
            field=models.CharField(editable=False, max_length=64, null=True),
        ),
        migrations.RunPython(fill_fingerprints, migrations.RunPython.noop),
        migrations.AlterField(
            model_name="connection",
            name="dsn_hash",
            field=models.CharField(editable=False, max_length=64),
        ),
        migrations.AlterUniqueTogether(name="connection", unique_together={("user", "dsn_hash")}),
    ]

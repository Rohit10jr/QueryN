from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from langgraph.checkpoint.postgres import PostgresSaver

from core.services import memory


class Command(BaseCommand):
    help = "Create LangGraph Postgres checkpoint + store tables"

    def handle(self, *args, **options):
        DB_URI = settings.DB_URI
        if not DB_URI:
            raise CommandError("DB_URI environment variable is not set")

        with PostgresSaver.from_conn_string(DB_URI) as checkpointer:
            checkpointer.setup()
        # Creating the tables embeds nothing, so no embedding model is needed yet.
        memory.setup_memory_store()

        self.stdout.write(
            self.style.SUCCESS("LangGraph Postgres checkpoint + store tables created successfully")
        )

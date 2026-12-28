"""Model routes.

`GET /api/models/` is for every signed-in user: it lists the chat models an
admin has enabled and names the default one. The model picker is built from it.
"""

from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from core.services import llm


class ModelListView(APIView):
    """The chat models a user may pick, and the one a new chat starts on.

    Response: `{"models": [{"id", "model", "name", "provider",
    "provider_label", "context_window", "max_output_tokens"}], "default": id}`.
    `id` is what the agent routes accept as `model`. With nothing set up the
    list is empty and `default` is null.
    """

    permission_classes = [IsAuthenticated]

    def get(self, request):
        return Response({"models": llm.enabled_models(), "default": llm.default_chat_ref()})

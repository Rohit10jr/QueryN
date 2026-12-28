"""Shared utilities for the core app."""

import logging

from pydantic import BaseModel, Field

logger = logging.getLogger(__name__)


# ── Title Generation ────────────────────────────────────────────────


class ChatTitleSchema(BaseModel):
    """Structured output schema for chat title generation."""

    title: str = Field(description="A short, descriptive title for the conversation")


# The title model may be a reasoning model, so the token budget must cover its
# reasoning as well as the title itself: with a budget sized for the title
# alone it can run out before emitting the structured output.
TITLE_MAX_TOKENS = 600


def _get_title_model():
    """The background model that names chats (built once, on first use)."""
    # Imported here: core.models imports this module, and llm reads the models.
    from core.services import llm

    return llm.background_model(
        "title",
        variant="chat-title",
        derive=lambda model: model.with_structured_output(ChatTitleSchema),
        temperature=0,
        max_tokens=TITLE_MAX_TOKENS,
        max_retries=2,
    )


def generate_chat_title(messages_text: str) -> str:
    """Generate a short conversation title from message content.

    Args:
        messages_text: The conversation text to summarize (typically first 1-2 messages).

    Returns:
        A short title string.
    """
    try:
        title_model = _get_title_model()
        response = title_model.invoke(
            f"Generate a short title (under 8 words) for this conversation:\n{messages_text}"
        )
        return response.title
    except Exception as e:
        logger.error(f"Title generation failed: {e}")
        return "New Chat"


# ── Schema project titles ───────────────────────────────────────────


class ProjectTitleSchema(BaseModel):
    """Structured output schema for a schema project's name and description."""

    name: str = Field(description="The catchy name of the project")
    description: str = Field(description="A short summary of what the database does")


PROJECT_TITLE_MAX_TOKENS = 1000

PROJECT_TITLE_PROMPT = """
You are a technical branding expert.
Your ONLY task is to populate the ProjectTitleSchema tool by analyzing the given database schema and generate a professional project name and description.

Analyze the following schema context:
{schema}
Instructions:
1. Generate a catchy 'name' (2-4 words).
2. Generate a 'description' (one short sentence) explaining the database's primary purpose.
3. Use proper capitalization and no punctuation, no quotes, no markdown.
4. Be concise and descriptive.
5. Example for users, posts, comments:
   name: Blog Platform
   description: A database system for managing user posts and engagement.
"""


def _get_project_title_model():
    """The background model that names schema projects."""
    from core.services import llm

    return llm.background_model(
        "title",
        variant="project-title",
        derive=lambda model: model.with_structured_output(ProjectTitleSchema),
        temperature=0.1,
        max_tokens=PROJECT_TITLE_MAX_TOKENS,
        timeout=60,
    )


def generate_project_title(schema_text: str) -> tuple[str, str] | None:
    """Name and describe a schema project from its schema.

    Returns (name, description), or None if the model call fails, so the
    caller keeps the name the project already has.
    """
    try:
        result = _get_project_title_model().invoke(PROJECT_TITLE_PROMPT.format(schema=schema_text))
        return result.name.strip(), result.description.strip()
    except Exception:
        logger.exception("Schema project title generation failed")
        return None

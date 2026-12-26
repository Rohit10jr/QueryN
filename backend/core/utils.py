"""Shared utilities for the core app."""

import logging
import os

from langchain_groq import ChatGroq
from pydantic import BaseModel, Field

from core.models import ChatSession

logger = logging.getLogger(__name__)


# ── Title Generation ────────────────────────────────────────────────


class ChatTitleSchema(BaseModel):
    """Structured output schema for chat title generation."""

    title: str = Field(description="A short, descriptive title for the conversation")


# Same Groq model the agents use. It is a reasoning model, so the token budget
# must cover its reasoning as well as the title itself: with a budget sized for
# the title alone it runs out before emitting the structured output and Groq
# rejects the call.
TITLE_MODEL = "openai/gpt-oss-120b"
TITLE_MAX_TOKENS = 300

_title_llm = None


def _get_title_model():
    """Lazy-load the title generation model (avoids import-time API calls)."""
    global _title_llm
    if _title_llm is None:
        llm = ChatGroq(
            model=TITLE_MODEL,
            temperature=0,
            max_tokens=TITLE_MAX_TOKENS,
            reasoning_effort="low",
            api_key=os.getenv("GROQ_API_KEY"),
            max_retries=2,
        )
        _title_llm = llm.with_structured_output(ChatTitleSchema)
    return _title_llm


# llm = ChatGroq(
#     model="llama-3.3-70b-versatile",
#     temperature=0,
#     max_tokens=50,
#     api_key=os.getenv("GROQ_API_KEY"),
#     max_retries=2,
# )
# _title_llm = llm.with_structured_output(ChatTitleSchema)
def generate_chat_title(messages_text: str) -> str:
    """Generate a short conversation title from message content.

    Args:
        messages_text: The conversation text to summarize (typically first 1-2 messages).

    Returns:
        A short title string.
    """
    try:
        # [??] why call _get_title_model() and not define it outside and call title_model directly in this function?
        title_model = _get_title_model()
        response = title_model.invoke(
            f"Generate a short title (under 8 words) for this conversation:\n{messages_text}"
        )
        return response.title
    except Exception as e:
        logger.error(f"Title generation failed: {e}")
        return "New Chat"


def generate_and_save_title(thread_id: str, messages_text: str) -> str:
    """Generate a title and update the ChatSession in the database.

    Args:
        thread_id: The thread_id of the ChatSession to update.
        messages_text: The conversation text to summarize.

    Returns:
        The generated title string.
    """
    title = generate_chat_title(messages_text)
    ChatSession.objects.filter(thread_id=thread_id).update(title=title)
    return title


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

_project_title_llm = None


def _get_project_title_model():
    """Lazy-load the project title model, like the chat title model above."""
    global _project_title_llm
    if _project_title_llm is None:
        llm = ChatGroq(
            model=TITLE_MODEL,
            temperature=0.1,
            max_tokens=PROJECT_TITLE_MAX_TOKENS,
            timeout=60,
            api_key=os.getenv("GROQ_API_KEY"),
        )
        _project_title_llm = llm.with_structured_output(ProjectTitleSchema)
    return _project_title_llm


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

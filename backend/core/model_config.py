"""Every model the backend uses, by the job it does.

This is the one place a model name is written. When the provider retires a
model, or a job should use a different one, change it here. Nothing else in
the backend names a model.

All chat models are served by Groq; embeddings by Google Gemini.
"""

# ── Models a user can pick for the SQL agent and the schema agents ──
# The client's model picker lists the same ids in the same order
# (frontend/src/components/model-picker.tsx); a test keeps the two in step.
AGENT_MODELS = (
    "openai/gpt-oss-120b",
    "qwen/qwen3.8-27b",
)
# Used when a request names no model, or one that is not in AGENT_MODELS.
DEFAULT_AGENT_MODEL = AGENT_MODELS[0]

# ── Background jobs: the user does not choose these ─────────────────
# Folding older turns of a long conversation into a summary.
SUMMARIZE_MODEL = "openai/gpt-oss-120b"
# The hybrid schema agent has summarised with the smaller model since it was
# written. Kept as it was; set it to SUMMARIZE_MODEL to make all agents alike.
HYBRID_SCHEMA_SUMMARIZE_MODEL = "qwen/qwen3.8-27b"
# Picking out facts worth remembering after an answer.
MEMORY_MODEL = "openai/gpt-oss-120b"
# Naming chats and schema projects.
TITLE_MODEL = "openai/gpt-oss-120b"

# ── Embeddings for long-term memory ─────────────────────────────────
# The vector column was created with this size. Changing the model or the size
# means recreating the memory store, not only editing these two lines.
EMBEDDING_MODEL = "gemini-embedding-001"
EMBEDDING_DIMS = 1536

# Every chat model named above. Tests use it to catch a retired model.
ALL_CHAT_MODELS = frozenset(
    {
        *AGENT_MODELS,
        SUMMARIZE_MODEL,
        HYBRID_SCHEMA_SUMMARIZE_MODEL,
        MEMORY_MODEL,
        TITLE_MODEL,
    }
)

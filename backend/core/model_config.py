"""The embedding model used for long-term memory.

Chat models are not named in the code: an admin sets them up, and
`core/services/llm.py` reads what they chose.

The vector column was created with this size. Changing the model or the size
means recreating the memory store, not only editing these two lines.
"""

EMBEDDING_MODEL = "gemini-embedding-001"
EMBEDDING_DIMS = 1536

"""The size of the vectors long-term memory stores.

No model is named in the code: an admin sets up the chat models and the
embedding model, and `core/services/llm.py` reads what they chose.

The vector column was created with this size, so an embedding model must
produce exactly this many numbers. Changing it means recreating the memory
store, not only editing this line.
"""

EMBEDDING_DIMS = 1536

"""Model names live in one place, and every part of the backend reads them there.

`core/model_config.py` names each model by the job it does. These tests keep
it that way: no other file may name a model, the agents must all offer the
same choices, the client's picker must match, and a model the provider has
retired must not be configured. No request is made.
"""

from __future__ import annotations

import re
from pathlib import Path

from core import model_config, sql_agent, utils
from core.services import memory, schema_graph, schema_graph_hybrid

# Model ids Groq has stopped serving. Calls to them fail with model_not_found.
RETIRED = {
    "llama-3.3-70b-versatile",
    "meta-llama/llama-4-scout-17b-16e-instruct",
    "qwen/qwen3-32b",
    "groq/compound",
}

AGENTS = (sql_agent, schema_graph, schema_graph_hybrid)
CORE = Path(__file__).resolve().parents[1]
# A quoted model id, such as "openai/gpt-oss-120b" or "gemini-embedding-001".
MODEL_ID = re.compile(
    r"""["'](?:openai|qwen|meta-llama|groq|llama|gemini|gpt|claude)[-/][\w./-]+["']"""
)


def test_no_other_file_names_a_model():
    offenders = []
    for path in CORE.rglob("*.py"):
        if "tests" in path.parts or path.name == "model_config.py":
            continue
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if MODEL_ID.search(line):
                offenders.append(f"{path.relative_to(CORE)}:{number}")
    assert offenders == [], "name the model in core/model_config.py instead"


def test_every_agent_offers_the_configured_models():
    for module in AGENTS:
        assert module.SUPPORTED_MODELS == model_config.AGENT_MODELS, module.__name__
        assert module.DEFAULT_MODEL == model_config.DEFAULT_AGENT_MODEL, module.__name__
    assert model_config.DEFAULT_AGENT_MODEL in model_config.AGENT_MODELS


def test_background_jobs_use_the_configured_models():
    assert sql_agent._summarizer_llm.model_name == model_config.SUMMARIZE_MODEL
    assert schema_graph._summarizer_llm.model_name == model_config.SUMMARIZE_MODEL
    assert (
        schema_graph_hybrid._summarizer_llm.model_name == model_config.HYBRID_SCHEMA_SUMMARIZE_MODEL
    )
    assert memory._extractor_llm.model_name == model_config.MEMORY_MODEL
    assert utils.TITLE_MODEL == model_config.TITLE_MODEL
    assert memory._embeddings.model.endswith(model_config.EMBEDDING_MODEL)
    assert memory.EMBED_DIMS == model_config.EMBEDDING_DIMS


def test_no_retired_model_is_configured():
    assert not model_config.ALL_CHAT_MODELS & RETIRED


def test_client_model_picker_matches_backend():
    picker = Path(__file__).resolve().parents[3] / "frontend/src/components/model-picker.tsx"
    ids = re.findall(r"\{ id: '([^']+)'", picker.read_text(encoding="utf-8"))
    assert tuple(ids) == model_config.AGENT_MODELS

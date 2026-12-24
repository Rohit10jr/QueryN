"""The model lists the agents expose must stay in step with each other.

Each agent keeps its own SUPPORTED_MODELS tuple and the client's model picker
mirrors them. A model present in one list but not another is silently swapped
for the default, so the lists are pinned together here. No request is made.
"""

from __future__ import annotations

import re
from pathlib import Path

from core import sql_agent
from core.services import schema_graph, schema_graph_hybrid

# Model ids Groq has stopped serving. Calls to them fail with model_not_found.
RETIRED = {
    "llama-3.3-70b-versatile",
    "meta-llama/llama-4-scout-17b-16e-instruct",
    "qwen/qwen3-32b",
    "groq/compound",
}

MODULES = (sql_agent, schema_graph, schema_graph_hybrid)


def test_agents_expose_the_same_models():
    assert sql_agent.SUPPORTED_MODELS == schema_graph.SUPPORTED_MODELS
    assert sql_agent.SUPPORTED_MODELS == schema_graph_hybrid.SUPPORTED_MODELS


def test_default_models_are_supported():
    for module in MODULES:
        assert module.DEFAULT_MODEL in module.SUPPORTED_MODELS, module.__name__


def test_no_retired_model_is_configured():
    configured = set()
    for module in MODULES:
        configured.update(module.SUPPORTED_MODELS)
        configured.add(module.DEFAULT_MODEL)
        configured.add(getattr(module, "SUMMARIZE_MODEL", module.DEFAULT_MODEL))
    assert not configured & RETIRED


def test_sql_graph_default_model_is_supported(monkeypatch, mocker):
    from core.services import sql_graph

    monkeypatch.delenv("SQL_AGENT_MODEL", raising=False)
    mocker.patch.object(sql_graph.ConnectionService, "get_sql_database")
    mocker.patch.object(sql_graph, "build_sql_tools", return_value=[])
    fake_groq = mocker.patch.object(sql_graph, "ChatGroq")

    connection = mocker.MagicMock(dialect="sqlite", type="sqlite")
    sql_graph.build_sql_agent(connection)

    assert fake_groq.call_args.kwargs["model"] in sql_agent.SUPPORTED_MODELS


def test_client_model_picker_matches_backend():
    picker = Path(__file__).resolve().parents[3] / "frontend/src/components/model-picker.tsx"
    ids = re.findall(r"\{ id: '([^']+)'", picker.read_text(encoding="utf-8"))
    assert tuple(ids) == sql_agent.SUPPORTED_MODELS

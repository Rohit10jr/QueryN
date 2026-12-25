"""Both schema agent designs are routed, and the client's route is the hybrid."""

from __future__ import annotations

from django.urls import resolve

from core.schema_agent import SchemaAgent
from core.schema_agent_hybrid import SchemaAgentHybrid


def test_the_default_route_serves_the_hybrid_design():
    assert resolve("/api/schema-agent/").func.view_class is SchemaAgentHybrid


def test_the_agentic_design_has_its_own_route():
    assert resolve("/api/schema-agent/agentic/").func.view_class is SchemaAgent

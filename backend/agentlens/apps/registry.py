"""Adapter registry. Adapters are the 'registered applications under test' the runner can invoke."""
from __future__ import annotations

from typing import Any

from agentlens.apps.base import Adapter, AdapterContext  # noqa: F401
from agentlens.apps.mock_agent import MockAgent
from agentlens.apps.mock_llm import MockLLM
from agentlens.apps.mock_rag import MockRAG

ADAPTER_TYPES: dict[str, str] = {"mock-llm": "llm", "mock-rag": "rag", "mock-agent": "agent", "agentflow": "agent"}
_FACTORIES = {"mock-llm": MockLLM, "mock-rag": MockRAG, "mock-agent": MockAgent}


def adapter_app_type(name: str) -> str:
    return ADAPTER_TYPES[name]


def get_adapter(name: str, params: dict[str, Any], *, settings: Any = None) -> Adapter:
    if name == "agentflow":
        from agentlens.apps.agentflow import AgentFlowAdapter

        base = getattr(settings, "agentflow_base_url", None) if settings is not None else None
        return AgentFlowAdapter(base_url=base or "", params=params)
    return _FACTORIES[name](params)  # type: ignore[return-value]  # KeyError for unknown

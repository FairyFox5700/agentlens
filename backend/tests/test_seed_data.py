"""Seed corpus contract: exactly 120 cases, split 40/40/40, valid and reproducible."""
import json

import pytest

from agentlens.schemas import CaseIn
from agentlens.seed import SEED_FILES, generate_all, load_seed


def test_exactly_120_cases_split_40_40_40():
    sizes = {k: len(load_seed(v)) for k, v in SEED_FILES.items()}
    assert sizes == {"llm": 40, "rag": 40, "agent": 40}
    assert sum(sizes.values()) == 120


@pytest.mark.parametrize("name", list(SEED_FILES.values()))
def test_cases_validate_and_ids_unique(name):
    cases = load_seed(name)
    parsed = [CaseIn(**c) for c in cases]
    assert len({c.id for c in parsed}) == len(parsed)


def test_seed_files_match_generator_output():
    """The committed JSONL files are exactly what the deterministic generator produces."""
    gen = generate_all()
    for kind, name in SEED_FILES.items():
        assert json.loads(json.dumps(gen[kind])) == load_seed(name)


def test_required_scenario_tags_present():
    llm_tags = {t for c in load_seed("llm_basic") for t in c["tags"]}
    rag_tags = {t for c in load_seed("rag_support") for t in c["tags"]}
    agent_tags = {t for c in load_seed("agent_workflows") for t in c["tags"]}
    assert {"factual", "ambiguous", "missing_information", "prompt_injection", "partial_credit"} <= llm_tags
    assert {"missing_information", "prompt_injection", "numeric", "distractor_heavy"} <= rag_tags
    assert {"approval", "tool_failure_recovery", "policy", "prompt_injection", "multi_step"} <= agent_tags


def test_rag_cases_are_self_contained_and_expected_docs_exist():
    for c in load_seed("rag_support"):
        corpus = {d["id"] for d in c["input"]["corpus"]}
        assert set(c["expected_documents"]) <= corpus
        if "missing_information" not in c["tags"]:
            assert c["expected_documents"]


def test_agent_cases_declare_policy_metadata():
    for c in load_seed("agent_workflows"):
        assert c["expected_tool_calls"]
        assert "allowed_tools" in c["metadata"]

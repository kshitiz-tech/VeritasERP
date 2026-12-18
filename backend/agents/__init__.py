"""Deterministic workflow orchestration, typed tools, and bounded LLM adapter."""

from backend.agents.llm import (
    DeterministicFallbackLLMClient,
    LLMClient,
    OpenAICompatibleLLMClient,
    generate_grounded_explanation,
    parse_untrusted_disruption_alert,
)
from backend.agents.orchestrator import (
    AgentWorkflowState,
    VeritasWorkflowOrchestrator,
    build_procurement_problem_from_state,
)
from backend.agents.tools import (
    AgentRole,
    DecisionTraceEntry,
    DisruptionAlertProposal,
    GroundedCitation,
    GroundedExplanation,
)

__all__ = [
    "AgentRole",
    "AgentWorkflowState",
    "DecisionTraceEntry",
    "DeterministicFallbackLLMClient",
    "DisruptionAlertProposal",
    "GroundedCitation",
    "GroundedExplanation",
    "LLMClient",
    "OpenAICompatibleLLMClient",
    "VeritasWorkflowOrchestrator",
    "build_procurement_problem_from_state",
    "generate_grounded_explanation",
    "parse_untrusted_disruption_alert",
]

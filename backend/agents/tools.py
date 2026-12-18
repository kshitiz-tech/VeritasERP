"""Typed agent tool schemas, decision trace entries, and grounded explanation models."""

from datetime import datetime
from enum import StrEnum

from pydantic import Field

from backend.domain.common import VeritasModel, utc_now
from backend.domain.decisions import DisruptionType


class AgentRole(StrEnum):
    """Eight deterministic specialist roles in the VeritasERP decision pipeline."""

    DISRUPTION_ANALYST = "DisruptionAnalyst"
    DEPENDENCY_ANALYST = "DependencyAnalyst"
    STRATEGY_PLANNER = "StrategyPlanner"
    SIMULATION_SPECIALIST = "SimulationSpecialist"
    OPTIMIZATION_SPECIALIST = "OptimizationSpecialist"
    VERIFICATION_SPECIALIST = "VerificationSpecialist"
    GOVERNANCE_SPECIALIST = "GovernanceSpecialist"
    EXPLANATION_SPECIALIST = "ExplanationSpecialist"


class DecisionTraceEntry(VeritasModel):
    """Deterministic tool-output record referenced by grounded explanations (AGENTS.md 2.2)."""

    trace_id: str = Field(min_length=1, max_length=64)
    role: AgentRole
    tool_name: str = Field(min_length=1, max_length=64)
    summary: str = Field(min_length=1, max_length=512)
    metrics: dict[str, float | int | str | bool] = Field(default_factory=dict)
    timestamp: datetime = Field(default_factory=utc_now)


class DisruptionAlertProposal(VeritasModel):
    """Validated disruption extraction from untrusted text (never authorizes writes)."""

    disruption_type: DisruptionType
    affected_entity_type: str = Field(min_length=1, max_length=64)
    affected_entity_id: str = Field(min_length=1, max_length=64)
    estimated_delay_days: float = Field(ge=0.0, le=365.0)
    severity: float = Field(gt=0.0, le=1.0)
    sanitized_description: str = Field(min_length=1, max_length=1024)
    injection_signals_detected: tuple[str, ...] = ()
    validated_against_erp_master: bool = True
    used_llm: bool = False


class GroundedCitation(VeritasModel):
    """Explicit link between a cited numerical claim and a deterministic trace entry."""

    trace_id: str = Field(min_length=1, max_length=64)
    field_key: str = Field(min_length=1, max_length=64)
    value: float | int | str | bool


class GroundedExplanation(VeritasModel):
    """Evidence-grounded natural language summary and counterfactual report."""

    executive_summary: str = Field(min_length=1, max_length=2000)
    counterfactual_explanation: str = Field(min_length=1, max_length=1000)
    citations: tuple[GroundedCitation, ...] = ()
    referenced_trace_ids: tuple[str, ...] = ()
    used_llm: bool = False
    llm_fallback_triggered: bool = False

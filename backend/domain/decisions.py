"""Decision, disruption, constraint, robustness, approval, and audit domain models."""

from datetime import datetime
from enum import StrEnum
from typing import Any

from pydantic import Field, model_validator

from backend.domain.common import (
    ApprovalStatus,
    CertificateType,
    MoneyAmount,
    OperatingMode,
    SourceProvenance,
    UncertaintyMetadata,
    VeritasModel,
    utc_now,
)


class DisruptionType(StrEnum):
    """Supported enterprise supply-chain disruption categories."""

    SUPPLIER_DELAY = "SUPPLIER_DELAY"
    SUPPLIER_FAILURE = "SUPPLIER_FAILURE"
    DEMAND_SPIKE = "DEMAND_SPIKE"
    INVENTORY_SHORTAGE = "INVENTORY_SHORTAGE"
    INVENTORY_MEASUREMENT_ERROR = "INVENTORY_MEASUREMENT_ERROR"
    WAREHOUSE_CAPACITY_REDUCTION = "WAREHOUSE_CAPACITY_REDUCTION"
    TRANSPORTATION_DISRUPTION = "TRANSPORTATION_DISRUPTION"
    FACILITY_OUTAGE = "FACILITY_OUTAGE"


class FeasibilityStatus(StrEnum):
    """Deterministic constraint satisfaction classification for a candidate action."""

    FEASIBLE = "FEASIBLE"
    INFEASIBLE = "INFEASIBLE"


class VerificationVerdict(StrEnum):
    """Stage F selective verification policy output."""

    PROCEED_WITH_APPROVAL = "PROCEED_WITH_APPROVAL"
    PROCEED_LOW_RISK = "PROCEED_LOW_RISK"
    REQUEST_INFORMATION = "REQUEST_INFORMATION"
    ESCALATE_HUMAN = "ESCALATE_HUMAN"
    RECALCULATE = "RECALCULATE"
    ABSTAIN = "ABSTAIN"


class DisruptionEvent(VeritasModel):
    """Observed disruption trigger entering the decision workflow."""

    id: str = Field(min_length=1, max_length=64)
    disruption_type: DisruptionType
    severity: float = Field(gt=0.0, le=1.0)
    affected_entity_type: str = Field(min_length=1, max_length=64)
    affected_entity_id: str = Field(min_length=1, max_length=64)
    estimated_delay_days: float = Field(default=0.0, ge=0.0)
    capacity_reduction_fraction: float = Field(default=0.0, ge=0.0, le=1.0)
    description: str = Field(min_length=1, max_length=1024)
    reported_at: datetime = Field(default_factory=utc_now)
    is_untrusted_text: bool = True
    provenance: SourceProvenance
    uncertainty: UncertaintyMetadata = Field(default_factory=UncertaintyMetadata)


class BusinessConstraint(VeritasModel):
    """Operational, SLA, capacity, MOQ, or financial rule checked deterministically."""

    id: str = Field(min_length=1, max_length=64)
    name: str = Field(min_length=1, max_length=128)
    constraint_type: str = Field(min_length=1, max_length=64)
    hard_limit: float
    unit: str = Field(min_length=1, max_length=32)
    is_hard: bool = True
    description: str = Field(min_length=1, max_length=512)


class BusinessAction(VeritasModel):
    """Candidate mitigation action evaluated by deterministic optimization/simulation."""

    id: str = Field(min_length=1, max_length=64)
    action_type: str = Field(min_length=1, max_length=64)
    title: str = Field(min_length=1, max_length=200)
    target_entity_ids: tuple[str, ...] = ()
    parameters: dict[str, Any] = Field(default_factory=dict)
    estimated_cost: MoneyAmount | None = None
    cost_breakdown: dict[str, float] = Field(default_factory=dict)
    expected_delay_days: float | None = Field(default=None, ge=0.0)
    feasibility_status: FeasibilityStatus = FeasibilityStatus.FEASIBLE
    violated_constraints: tuple[str, ...] = ()
    provenance: SourceProvenance

    @model_validator(mode="after")
    def validate_feasibility_reasons(self) -> "BusinessAction":
        """Require explicit violation reasons when marked infeasible."""
        if (
            self.feasibility_status == FeasibilityStatus.INFEASIBLE
            and not self.violated_constraints
        ):
            raise ValueError("Infeasible BusinessAction must list violated_constraints")
        return self


class RobustnessCertificate(VeritasModel):
    """Mathematical robustness output with explicit epistemic certificate classification."""

    id: str = Field(min_length=1, max_length=64)
    decision_id: str = Field(min_length=1, max_length=64)
    certificate_type: CertificateType
    norm_type: str = Field(min_length=1, max_length=64)
    scaling_description: str = Field(min_length=1, max_length=256)
    radius_value: float = Field(ge=0.0)
    epsilon_regret_threshold: float | None = Field(default=None, ge=0.0)
    epsilon_radius_value: float | None = Field(default=None, ge=0.0)
    closest_rival_action_id: str | None = Field(default=None, max_length=64)
    dominant_parameter: str | None = Field(default=None, max_length=64)
    counterfactual_summary: str = Field(min_length=1, max_length=512)
    is_certified_lower_bound: bool
    computed_at: datetime = Field(default_factory=utc_now)

    @model_validator(mode="after")
    def validate_certificate_honesty(self) -> "RobustnessCertificate":
        """Enforce AGENTS.md 1.3: heuristics cannot claim certified lower bounds."""
        if (
            self.certificate_type == CertificateType.HEURISTIC_ESTIMATE
            and self.is_certified_lower_bound
        ):
            raise ValueError("HEURISTIC_ESTIMATE cannot set is_certified_lower_bound=True")
        if (
            self.certificate_type == CertificateType.FEASIBLE_UPPER_BOUND
            and self.is_certified_lower_bound
        ):
            raise ValueError("FEASIBLE_UPPER_BOUND cannot claim is_certified_lower_bound=True")
        return self


class Decision(VeritasModel):
    """Complete optimization and verification recommendation for a disruption."""

    id: str = Field(min_length=1, max_length=64)
    disruption_id: str = Field(min_length=1, max_length=64)
    operating_mode: OperatingMode
    selected_action_id: str | None = Field(default=None, max_length=64)
    candidate_actions: tuple[BusinessAction, ...] = ()
    optimal_cost: MoneyAmount | None = None
    optimality_status: str = Field(min_length=1, max_length=64)
    verification_verdict: VerificationVerdict
    robustness_certificate: RobustnessCertificate | None = None
    explanation_trace_ids: tuple[str, ...] = ()
    created_at: datetime = Field(default_factory=utc_now)
    provenance: SourceProvenance


class ApprovalRequest(VeritasModel):
    """Human-in-the-loop governance gate before any consequential execution."""

    id: str = Field(min_length=1, max_length=64)
    decision_id: str = Field(min_length=1, max_length=64)
    required_role: str = Field(min_length=1, max_length=64)
    requested_by: str = Field(min_length=1, max_length=64)
    status: ApprovalStatus = ApprovalStatus.PENDING_APPROVAL
    rationale: str = Field(min_length=1, max_length=512)
    financial_exposure: MoneyAmount
    created_at: datetime = Field(default_factory=utc_now)
    expires_at: datetime
    decided_by: str | None = Field(default=None, max_length=64)
    decided_at: datetime | None = None
    decision_note: str | None = Field(default=None, max_length=512)

    @model_validator(mode="after")
    def validate_approval_lifecycle(self) -> "ApprovalRequest":
        """Ensure expiration follows creation and resolved requests record actor."""
        if self.expires_at <= self.created_at:
            raise ValueError("expires_at must be strictly after created_at")
        if (
            self.status in (ApprovalStatus.APPROVED, ApprovalStatus.REJECTED)
            and self.decided_by is None
        ):
            raise ValueError("Approved or rejected requests must record decided_by")
        return self


class AuditEvent(VeritasModel):
    """Append-only tamper-evident audit trail record."""

    id: str = Field(min_length=1, max_length=64)
    sequence_number: int = Field(ge=0)
    event_type: str = Field(min_length=1, max_length=64)
    actor: str = Field(min_length=1, max_length=64)
    operating_mode: OperatingMode
    entity_type: str = Field(min_length=1, max_length=64)
    entity_id: str = Field(min_length=1, max_length=64)
    payload: dict[str, Any] = Field(default_factory=dict)
    payload_hash: str = Field(min_length=16, max_length=128)
    prev_hash: str = Field(min_length=1, max_length=128)
    timestamp: datetime = Field(default_factory=utc_now)

"""Pydantic v2 request and response contracts for the VeritasERP REST API."""

from typing import Literal

from pydantic import Field

from backend.agents import (
    DecisionTraceEntry,
    DisruptionAlertProposal,
    GroundedExplanation,
)
from backend.domain.common import OperatingMode, VeritasModel
from backend.domain.decisions import (
    ApprovalRequest,
    AuditEvent,
    BusinessAction,
    DisruptionEvent,
    VerificationVerdict,
)
from backend.domain.master_data import (
    InventoryRecord,
    Material,
    ProductionFacility,
    Supplier,
    Warehouse,
)
from backend.domain.operations import (
    BillOfMaterials,
    ProductionOrder,
    PurchaseOrder,
    SalesOrder,
)
from backend.governance import (
    AuditChainVerificationResult,
    ExecutionOutcome,
    SanitizedUntrustedPayload,
    UserRole,
)
from backend.graph.schema import (
    AlternativeSupplierOption,
    DisruptionPropagationResult,
    NodeType,
    SubstituteInventoryOption,
)
from backend.integrations.base import ProviderCapabilities
from backend.integrations.sap.process_mining_summary import ProcessMiningSummary
from backend.optimization import (
    MitigationAllocationPlan,
    OptimizationResult,
    ProcurementProblemInstance,
)
from backend.prediction import (
    CalibrationMetrics,
    IntervalPrediction,
    ProbabilityPrediction,
    RegressionEvaluation,
)
from backend.robustness import (
    NormType,
    RegretMetrics,
    RobustnessAnalysisResult,
    SelectivePolicyDecision,
)
from backend.simulation.des import SimulationMetrics


class ScenarioRunRequest(VeritasModel):
    """Trigger or switch scenario workflow execution."""

    scenario_type: Literal["prot_001", "small_v1", "medium_v1"] = "prot_001"
    seed: int = Field(default=42, ge=0, le=1_000_000)
    sim_replications: int = Field(default=100, ge=10, le=2000)
    epsilon_regret: float = Field(default=500.0, ge=0.0, le=100_000.0)
    custom_alert_text: str | None = Field(default=None, max_length=2000)


class OverviewResponse(VeritasModel):
    """Enterprise overview KPIs and provenance banner data."""

    operating_mode: OperatingMode
    scenario_id: str
    seed: int
    provider_capabilities: ProviderCapabilities
    entity_counts: dict[str, int]
    active_disruption: DisruptionEvent
    selected_action_id: str | None
    optimal_cost_amount: float | None
    optimal_cost_currency: str = "USD"
    verification_verdict: VerificationVerdict
    pwa_exact_radius: float
    is_infinite_radius: bool
    audit_event_count: int
    audit_chain_valid: bool
    process_mining_summary: ProcessMiningSummary | None = None


class ERPStateResponse(VeritasModel):
    """Full observable ERP state tables and authentic SAP Sandbox OData contract samples."""

    operating_mode: OperatingMode
    scenario_id: str
    seed: int
    suppliers: tuple[Supplier, ...]
    materials: tuple[Material, ...]
    warehouses: tuple[Warehouse, ...]
    inventory_records: tuple[InventoryRecord, ...]
    bills_of_materials: tuple[BillOfMaterials, ...]
    production_facilities: tuple[ProductionFacility, ...]
    production_orders: tuple[ProductionOrder, ...]
    purchase_orders: tuple[PurchaseOrder, ...]
    sales_orders: tuple[SalesOrder, ...]
    sap_sandbox_recorded_suppliers: tuple[Supplier, ...] = ()
    sap_sandbox_recorded_materials: tuple[Material, ...] = ()
    sap_sandbox_recorded_orders: tuple[PurchaseOrder, ...] = ()
    sap_sandbox_notice: str = (
        "SAP Sandbox contract samples are parsed from recorded S/4HANA OData V2/V4 fixtures "
        "tagged source=sap_sandbox and kept strictly separate from synthetic optimization state."
    )


class PredictionDiagnostics(VeritasModel):
    """Statistical baseline intervals, calibration metrics, and disruption exceedance risk."""

    delay_prediction: IntervalPrediction
    delay_eval: RegressionEvaluation
    demand_forecast: IntervalPrediction
    stockout_risk: ProbabilityPrediction
    stockout_calibration: CalibrationMetrics
    disruption_risk: ProbabilityPrediction


class DisruptionInvestigationResponse(VeritasModel):
    """Disruption details, sanitization signals, predictions, and trace-grounded explanation."""

    operating_mode: OperatingMode
    scenario_id: str
    disruption: DisruptionEvent
    injection_signals_detected: tuple[str, ...] = ()
    completeness_score: float
    prediction_diagnostics: PredictionDiagnostics
    trace_entries: tuple[DecisionTraceEntry, ...]
    explanation: GroundedExplanation


class AlertSanitizationTestRequest(VeritasModel):
    """Payload to test untrusted supplier text isolation without mutating ERP state."""

    raw_alert_text: str = Field(min_length=1, max_length=2000)


class AlertSanitizationTestResponse(VeritasModel):
    """Result of untrusted-input sanitization and schema-validated alert extraction."""

    sanitized: SanitizedUntrustedPayload
    proposal: DisruptionAlertProposal


class GraphNodeView(VeritasModel):
    """Render-ready node metadata for the interactive Knowledge Graph explorer."""

    node_id: str
    entity_id: str
    node_type: NodeType
    hop_distance: int | None = None
    propagated_delay_days: float = 0.0
    slack_days: float | None = None
    importance_score: float = 0.0
    is_on_critical_path: bool = False
    is_source: bool = False


class GraphEdgeView(VeritasModel):
    """Render-ready directed edge in the disruption impact subgraph."""

    source: str
    target: str
    edge_type: str


class GraphImpactResponse(VeritasModel):
    """Knowledge graph propagation, nodes, edges, and recovery options."""

    operating_mode: OperatingMode
    propagation: DisruptionPropagationResult
    nodes: tuple[GraphNodeView, ...]
    edges: tuple[GraphEdgeView, ...]
    alternative_suppliers: tuple[AlternativeSupplierOption, ...]
    substitute_inventory: tuple[SubstituteInventoryOption, ...]


class CRNDiagnostics(VeritasModel):
    """Empirical proof of Common Random Numbers variance reduction on top two strategies."""

    compared_plan_ids: tuple[str, str]
    num_trials: int
    replications_per_trial: int
    crn_diff_variance: float
    independent_diff_variance: float
    variance_reduction_pct: float


class StrategyComparisonResponse(VeritasModel):
    """Candidate strategies, explicit rejections, MILP/oracle, and SimPy CRN metrics."""

    operating_mode: OperatingMode
    problem: ProcurementProblemInstance
    candidate_plans: tuple[MitigationAllocationPlan, ...]
    feasible_plans: tuple[MitigationAllocationPlan, ...]
    rejected_plans: tuple[MitigationAllocationPlan, ...]
    milp_result: OptimizationResult
    oracle_result: OptimizationResult | None = None
    simulation_metrics: tuple[SimulationMetrics, ...]
    crn_diagnostics: CRNDiagnostics | None = None


class SliderBound(VeritasModel):
    """Slider configuration for Robustness Laboratory controls."""

    parameter_name: str
    unit: str
    nominal_value: float
    scale: float
    min_delta: float
    max_delta: float
    step: float


class SensitivityPoint(VeritasModel):
    """One point along the lead-time perturbation sensitivity curve."""

    delta_lead_time_days: float
    costs_by_plan_id: dict[str, float]
    feasible_by_plan_id: dict[str, bool]


class PhaseGridPoint(VeritasModel):
    """One sample on the 2D (lead_time, backup_price) decision-boundary phase grid."""

    delta_lead_time_days: float
    delta_backup_unit_price_usd: float
    winner_id: str | None
    is_nominal_winner_feasible: bool
    norm_l2: float
    realized_regret: float


class EpsilonCurvePoint(VeritasModel):
    """Monotonicity point (epsilon, r_eps*) on the Stage E regret-robustness curve."""

    epsilon: float
    epsilon_radius: float
    is_infinite: bool


class UnitInvarianceCheck(VeritasModel):
    """Live proof that converting days -> hours leaves standardized r*(x) invariant."""

    radius_days: float
    radius_hours: float
    abs_difference: float
    is_invariant: bool


class RobustnessLabResponse(VeritasModel):
    """Full Stage A-F epistemic robustness view with 2D phase grid and curves."""

    operating_mode: OperatingMode
    parameter_names: tuple[str, ...]
    units_map: dict[str, str]
    slider_bounds: tuple[SliderBound, ...]
    pwa_exact: RobustnessAnalysisResult
    epsilon_exact: RobustnessAnalysisResult | None
    sim_upper_bound: RobustnessAnalysisResult | None
    sim_heuristic: RobustnessAnalysisResult | None
    regret_metrics: RegretMetrics
    policy_decision: SelectivePolicyDecision
    sensitivity_sweep: tuple[SensitivityPoint, ...]
    phase_grid: tuple[PhaseGridPoint, ...] = ()
    epsilon_curve: tuple[EpsilonCurvePoint, ...] = ()
    unit_invariance_check: UnitInvarianceCheck | None = None
    mahalanobis_radius: float | None = None
    mahalanobis_chi2_coverage: float | None = None
    chebyshev_coverage_lower_bound: float | None = None


class InteractivePerturbationRequest(VeritasModel):
    """Interactive perturbation slider query sent by the Robustness Laboratory UI."""

    delta_incumbent_lead_time_days: float = 0.0
    delta_backup_unit_price_usd: float = 0.0
    epsilon_regret: float = Field(default=500.0, ge=0.0, le=100_000.0)
    norm_type: NormType = NormType.L2


class PerturbedActionEvaluation(VeritasModel):
    """Backend-computed cost & feasibility for one action at x + delta."""

    plan_id: str
    action_type: str
    perturbed_cost: float
    is_feasible: bool
    violated_constraints: tuple[str, ...] = ()


class InteractivePerturbationResponse(VeritasModel):
    """Exact backend robustness evaluation at slider perturbation delta."""

    norm_type: NormType
    standardized_radius: float
    exact_radius: float
    epsilon_radius: float
    is_infinite_exact_radius: bool
    is_infinite_epsilon_radius: bool
    within_exact_ball: bool
    within_epsilon_ball: bool
    nominal_winner_id: str | None
    perturbed_winner_id: str | None
    decision_flipped: bool
    nominal_winner_feasible_at_perturbed: bool
    realized_regret: float
    regret_exceeds_epsilon: bool
    chi2_coverage_at_delta: float | None = None
    parameter_contributions: dict[str, float]
    action_evaluations: tuple[PerturbedActionEvaluation, ...]


class ApprovalsStateResponse(VeritasModel):
    """Pending/resolved approvals, execution outcomes, and post-hoc evaluator harness."""

    operating_mode: OperatingMode
    veritas_allow_sap_writes: bool
    selected_action: BusinessAction | None = None
    approvals: tuple[ApprovalRequest, ...]
    execution_outcomes: tuple[ExecutionOutcome, ...]
    post_hoc_realized: dict[str, float | str | bool] | None = None


class ResolveApprovalRequest(VeritasModel):
    """Operator approval/rejection payload."""

    approver_id: str = Field(default="director-01", min_length=1, max_length=64)
    approver_role: UserRole = UserRole.PLANT_DIRECTOR
    approved: bool = True
    note: str = Field(default="Approved via VeritasERP Approval Center", max_length=512)
    execute_if_approved: bool = True
    idempotency_key: str = Field(default="", max_length=128)


class AuditExplorerResponse(VeritasModel):
    """Tamper-evident hash-chained audit event log and chain verification status."""

    operating_mode: OperatingMode
    events: tuple[AuditEvent, ...]
    verification: AuditChainVerificationResult


class RunTelemetry(VeritasModel):
    """Measured deterministic telemetry from the latest executed scenario."""

    scenario_id: str
    seed: int
    milp_solve_time_seconds: float
    oracle_solve_time_seconds: float | None
    optimality_gap: float | None
    sim_replications: int
    crn_enabled: bool
    pwa_exact_radius: float
    epsilon_regret_radius: float | None
    audit_chain_valid: bool


class Phase7BaselineMetric(VeritasModel):
    """Verified per-baseline summary loaded from Phase 7 benchmark JSON."""

    baseline_id: str
    total_trials: int
    execution_coverage_rate: float
    realized_regret_mean: float
    realized_regret_ci_95_low: float
    realized_regret_ci_95_high: float
    sla_breach_rate: float
    catastrophic_failure_rate: float
    hazard_prevention_rate: float
    unauthorized_write_rate: float
    mean_wall_time_ms: float


class Phase7BenchmarkSummary(VeritasModel):
    """Compact verified summary of executed Phase 7 benchmarks."""

    suite_version: str
    generated_at: str
    total_trials: int
    tuning_split_disjoint_verified: bool
    baselines: tuple[Phase7BaselineMetric, ...]
    ablations: dict[str, float | int | bool]


class BenchmarksResponse(VeritasModel):
    """Verified process-mining summary and live run telemetry (no fabricated numbers)."""

    operating_mode: OperatingMode
    process_mining_summary: ProcessMiningSummary | None
    latest_run_telemetry: RunTelemetry
    phase7_benchmark_suite_status: str = "PENDING_PHASE_7_EXECUTION"
    phase7_summary: Phase7BenchmarkSummary | None = None
    notice: str = (
        "Phase 7 held-out benchmark tables are not yet executed; only verified offline "
        "process-mining artifacts and measured scenario telemetry are displayed."
    )

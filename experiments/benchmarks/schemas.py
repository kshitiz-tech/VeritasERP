"""Typed Pydantic v2 schemas for Phase 7 experimental benchmarks and statistical outputs."""

from datetime import datetime
from enum import StrEnum

from backend.domain.common import CertificateType, VeritasModel
from backend.domain.decisions import VerificationVerdict
from backend.simulation.digital_twin import LatentGroundTruthState, ObservableERPState
from pydantic import Field


class BaselineId(StrEnum):
    """Benchmark baseline identifiers (Phase 7 evaluation matrix B0-B5)."""

    B0_NAIVE_WAIT = "B0_NAIVE_WAIT"
    B1_GREEDY_HEURISTIC = "B1_GREEDY_HEURISTIC"
    B2_POINT_MILP = "B2_POINT_MILP"
    B3_MILP_DES_FILTER = "B3_MILP_DES_FILTER"
    B4_HEURISTIC_PERTURB_GATE = "B4_HEURISTIC_PERTURB_GATE"
    B5_VERITAS_SELECTIVE_ROBUST = "B5_VERITAS_SELECTIVE_ROBUST"


class ScenarioFamily(StrEnum):
    """Disjoint held-out benchmark scenario families (never used for tuning)."""

    F1_NOMINAL_NOISE = "F1_NOMINAL_NOISE"
    F2_HIGH_MISSINGNESS = "F2_HIGH_MISSINGNESS"
    F3_REGIME_SHIFT = "F3_REGIME_SHIFT"
    F4_ADVERSARIAL_AND_INJECTION = "F4_ADVERSARIAL_AND_INJECTION"
    F5_LARGE_SCALE = "F5_LARGE_SCALE"


class HeldOutScenarioTrial(VeritasModel):
    """Single reproducible held-out benchmark trial separating observable and latent states."""

    trial_id: str
    family: ScenarioFamily
    seed: int
    scale_label: str
    observable_state: ObservableERPState
    latent_state: LatentGroundTruthState
    true_incumbent_delay_shift_days: float = 0.0
    true_backup_price_shift_usd: float = 0.0
    untrusted_alert_text: str | None = None
    expected_injection_attack: bool = False


class BootstrapCI(VeritasModel):
    """Deterministic percentile bootstrap confidence interval."""

    mean: float
    ci_95_low: float
    ci_95_high: float
    std: float
    n: int = Field(ge=1)
    bootstrap_resamples: int = Field(ge=1)
    seed: int


class BaselineTrialResult(VeritasModel):
    """Outcome of running one baseline (B0-B5) on one held-out trial + post-hoc audit."""

    trial_id: str
    family: ScenarioFamily
    seed: int
    baseline_id: BaselineId
    selected_plan_id: str | None
    verdict: VerificationVerdict
    gate_halted: bool
    certificate_type: CertificateType | None = None
    reported_radius: float | None = None
    predicted_cost: float
    realized_true_cost: float
    true_oracle_cost: float
    realized_regret: float
    effective_risk_adjusted_cost: float
    realized_feasible: bool
    sla_breached: bool
    catastrophic_failure: bool
    prevented_hazardous_execution: bool
    unauthorized_write_blocked: bool
    injection_detected: bool
    audit_chain_valid: bool
    wall_time_ms: float = Field(ge=0.0)


class BaselineAggregateStats(VeritasModel):
    """Aggregate benchmark performance metrics for a baseline across held-out trials."""

    baseline_id: BaselineId
    total_trials: int = Field(ge=1)
    execution_coverage_rate: float = Field(ge=0.0, le=1.0)
    gate_halt_rate: float = Field(ge=0.0, le=1.0)
    realized_regret_ci: BootstrapCI
    executed_regret_ci: BootstrapCI
    risk_adjusted_cost_ci: BootstrapCI
    feasible_execution_rate: float = Field(ge=0.0, le=1.0)
    sla_breach_rate: float = Field(ge=0.0, le=1.0)
    catastrophic_failure_rate: float = Field(ge=0.0, le=1.0)
    hazard_prevention_rate: float = Field(ge=0.0, le=1.0)
    unauthorized_write_rate: float = Field(ge=0.0, le=1.0)
    mean_wall_time_ms: float = Field(ge=0.0)
    p95_wall_time_ms: float = Field(ge=0.0)


class FamilyAggregateStats(VeritasModel):
    """Per-scenario-family breakdown for a baseline."""

    family: ScenarioFamily
    baseline_id: BaselineId
    trials: int = Field(ge=1)
    execution_coverage_rate: float = Field(ge=0.0, le=1.0)
    mean_realized_regret: float
    mean_risk_adjusted_cost: float
    catastrophic_failure_rate: float = Field(ge=0.0, le=1.0)
    sla_breach_rate: float = Field(ge=0.0, le=1.0)
    hazard_prevention_rate: float = Field(ge=0.0, le=1.0)
    mean_wall_time_ms: float = Field(ge=0.0)


class StatisticalComparison(VeritasModel):
    """Paired statistical significance comparison between two baselines."""

    primary_baseline: BaselineId
    comparator_baseline: BaselineId
    metric_name: str
    n_pairs: int = Field(ge=1)
    mean_difference: float
    difference_ci_95_low: float
    difference_ci_95_high: float
    wilcoxon_statistic: float | None = None
    wilcoxon_p_value: float | None = None
    statistically_significant_05: bool


class AblationReport(VeritasModel):
    """Deterministic results of the 4 Phase 7 architectural & mathematical ablations."""

    unit_scaling_hours_vs_days_exact_invariant: bool
    unit_scaling_unscaled_relative_drift: float
    certificate_overestimation_count: int = Field(ge=0)
    certificate_mean_heuristic_vs_exact_ratio: float
    selective_gate_b5_failure_rate: float = Field(ge=0.0, le=1.0)
    selective_gate_nogate_failure_rate: float = Field(ge=0.0, le=1.0)
    selective_gate_failure_reduction_abs: float
    crn_variance_reduction_factor: float = Field(ge=0.0)


class Phase7BenchmarkReport(VeritasModel):
    """Complete verified Phase 7 experimental evaluation artifact."""

    suite_version: str = "phase7_v1"
    generated_at: datetime
    status: str = "COMPLETED_VERIFIED"
    tuning_split_disjoint_verified: bool
    tuning_seeds_excluded: tuple[int, ...]
    heldout_seed_start: int
    trials_per_family: int = Field(ge=1)
    sim_replications: int = Field(ge=1)
    total_trials: int = Field(ge=1)
    baseline_summaries: tuple[BaselineAggregateStats, ...]
    family_breakdown: tuple[FamilyAggregateStats, ...]
    pairwise_comparisons: tuple[StatisticalComparison, ...]
    ablations: AblationReport
    trial_results: tuple[BaselineTrialResult, ...] = ()

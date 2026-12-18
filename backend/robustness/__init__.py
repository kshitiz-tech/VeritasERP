"""Decision robustness verification core (Stages A-F)."""

from backend.robustness.analytical import solve_stage_a_pairwise, solve_stage_b_multi_action
from backend.robustness.bounds import (
    HingeTerm,
    PiecewiseAffineActionModel,
    RegretMetrics,
    StageDBoundBundle,
    compute_lipschitz_lower_bound,
    compute_local_heuristic_radius,
    compute_regret_metrics,
    search_feasible_upper_bound,
    solve_pwa_hinge_exact,
    verify_nonlinear_robustness,
)
from backend.robustness.constrained import solve_stage_c_constrained
from backend.robustness.metrics import AdmissibleDomain, NormType, PerturbationMetric
from backend.robustness.models import (
    AffineActionModel,
    FlipMechanism,
    LinearConstraint,
    NonlinearActionModel,
    PairwiseFlipResult,
    RobustnessAnalysisResult,
)
from backend.robustness.policy import (
    SelectivePolicyDecision,
    SelectivePolicyThresholds,
    StateCompletenessReport,
    ValueOfInformationItem,
    evaluate_selective_policy,
    rank_value_of_information,
)
from backend.robustness.procurement import (
    build_procurement_nonlinear_models,
    build_procurement_pwa_models,
    default_procurement_metric,
)

__all__ = [
    "AdmissibleDomain",
    "AffineActionModel",
    "FlipMechanism",
    "HingeTerm",
    "LinearConstraint",
    "NonlinearActionModel",
    "NormType",
    "PairwiseFlipResult",
    "PerturbationMetric",
    "PiecewiseAffineActionModel",
    "RegretMetrics",
    "RobustnessAnalysisResult",
    "SelectivePolicyDecision",
    "SelectivePolicyThresholds",
    "StageDBoundBundle",
    "StateCompletenessReport",
    "ValueOfInformationItem",
    "build_procurement_nonlinear_models",
    "build_procurement_pwa_models",
    "compute_lipschitz_lower_bound",
    "compute_local_heuristic_radius",
    "compute_regret_metrics",
    "default_procurement_metric",
    "evaluate_selective_policy",
    "rank_value_of_information",
    "search_feasible_upper_bound",
    "solve_pwa_hinge_exact",
    "solve_stage_a_pairwise",
    "solve_stage_b_multi_action",
    "solve_stage_c_constrained",
    "verify_nonlinear_robustness",
]

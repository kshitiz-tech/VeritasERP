"""Phase 7 architectural & mathematical ablation suite."""

import math
from collections.abc import Sequence

import numpy as np
from backend.domain.common import CertificateType
from backend.optimization import evaluate_allocation_plan
from backend.robustness import (
    AdmissibleDomain,
    AffineActionModel,
    NormType,
    PerturbationMetric,
    build_procurement_nonlinear_models,
    build_procurement_pwa_models,
    compute_local_heuristic_radius,
    default_procurement_metric,
    solve_pwa_hinge_exact,
    solve_stage_a_pairwise,
)
from backend.simulation.des import SupplyChainSimulator

from experiments.benchmarks.baselines import _prepare_observable_context
from experiments.benchmarks.schemas import (
    AblationReport,
    BaselineId,
    BaselineTrialResult,
    HeldOutScenarioTrial,
)


def _ablation_unit_scaling() -> tuple[bool, float]:
    """Verify standardized S=diag(1/sigma) days->hours invariance vs unscaled Euclidean drift."""
    metric_days = PerturbationMetric(
        parameter_names=("lead_time", "backup_price"),
        units_map={"lead_time": "days", "backup_price": "USD/unit"},
        norm_type=NormType.L2,
        scales=(2.0, 8.0),
    )
    metric_hours = PerturbationMetric(
        parameter_names=("lead_time", "backup_price"),
        units_map={"lead_time": "hours", "backup_price": "USD/unit"},
        norm_type=NormType.L2,
        scales=(48.0, 8.0),
    )
    a0_days = AffineActionModel(action_id="WAIT", weights=(1200.0, 0.0), bias=5000.0)
    a1_days = AffineActionModel(action_id="SWITCH", weights=(0.0, 180.0), bias=6200.0)
    a0_hours = AffineActionModel(action_id="WAIT", weights=(1200.0 / 24.0, 0.0), bias=5000.0)
    a1_hours = AffineActionModel(action_id="SWITCH", weights=(0.0, 180.0), bias=6200.0)
    x0_days = np.array([10.0, 68.0], dtype=np.float64)
    x0_hours = np.array([240.0, 68.0], dtype=np.float64)
    res_days = solve_stage_a_pairwise(a0_days, a1_days, x0_days, metric_days)
    res_hours = solve_stage_a_pairwise(a0_hours, a1_hours, x0_hours, metric_hours)
    exact_invariant = math.isclose(res_days.radius, res_hours.radius, rel_tol=1e-9, abs_tol=1e-9)

    # Compare naive unscaled L2 (scales=(1.0, 1.0)) under days vs hours unit change.
    unscaled_days = solve_stage_a_pairwise(
        a0_days,
        a1_days,
        x0_days,
        PerturbationMetric(
            parameter_names=("lead_time", "backup_price"),
            units_map={"lead_time": "days", "backup_price": "USD/unit"},
            norm_type=NormType.L2,
            scales=(1.0, 1.0),
        ),
    )
    unscaled_hours = solve_stage_a_pairwise(
        a0_hours,
        a1_hours,
        x0_hours,
        PerturbationMetric(
            parameter_names=("lead_time", "backup_price"),
            units_map={"lead_time": "hours", "backup_price": "USD/unit"},
            norm_type=NormType.L2,
            scales=(1.0, 1.0),
        ),
    )
    drift = abs(unscaled_hours.radius - unscaled_days.radius) / max(1e-9, unscaled_days.radius)
    return exact_invariant, round(float(drift), 4)


def _ablation_crn_variance(trials: Sequence[HeldOutScenarioTrial]) -> float:
    """Measure paired difference variance reduction ratio Var_indep / Var_CRN on SimPy DES."""
    sample = trials[0]
    obs = sample.observable_state
    disr = obs.disruption_events[0]
    problem, _c, _candidates, _feasible = _prepare_observable_context(obs, disr)
    inc = problem.suppliers[0]
    net_qty = max(40.0, problem.required_quantity - problem.on_hand_usable_units)
    plan_wait = evaluate_allocation_plan(
        problem,
        plan_id="ACT-ABL-WAIT",
        action_type="WAIT_FOR_INCUMBENT",
        title="Ablation wait",
        order_quantities_normal={inc.supplier_id: net_qty},
    )
    plan_exp = evaluate_allocation_plan(
        problem,
        plan_id="ACT-ABL-EXP",
        action_type="EXPEDITE_INCUMBENT",
        title="Ablation expedite",
        order_quantities_expedited={inc.supplier_id: net_qty},
    )
    plans = (plan_wait, plan_exp)

    batch_diffs_crn: list[float] = []
    batch_diffs_indep: list[float] = []
    for batch_seed in range(3000, 3020):
        m_crn = SupplyChainSimulator(seed=batch_seed).evaluate_actions(
            problem, plans, num_replications=25, use_crn=True
        )
        m_ind = SupplyChainSimulator(seed=batch_seed).evaluate_actions(
            problem, plans, num_replications=25, use_crn=False
        )
        batch_diffs_crn.append(m_crn[0].expected_total_cost - m_crn[1].expected_total_cost)
        batch_diffs_indep.append(m_ind[0].expected_total_cost - m_ind[1].expected_total_cost)

    var_crn = float(np.var(batch_diffs_crn, ddof=1))
    var_ind = float(np.var(batch_diffs_indep, ddof=1))
    return round(var_ind / max(var_crn, 1e-6), 4)


def run_ablation_suite(
    trials: Sequence[HeldOutScenarioTrial],
    results: Sequence[BaselineTrialResult],
) -> AblationReport:
    """Compute all 4 architectural/mathematical ablations from verified runs."""
    exact_invariant, unscaled_drift = _ablation_unit_scaling()

    # Ablation 2: Heuristic local estimate vs Exact PWA certified radius
    overest_count = 0
    ratios: list[float] = []
    for trial in trials[: min(20, len(trials))]:
        obs = trial.observable_state
        disr = obs.disruption_events[0]
        problem, _c, candidates, _f = _prepare_observable_context(obs, disr)
        metric, x0, dom = default_procurement_metric(problem)
        pwa = solve_pwa_hinge_exact(
            build_procurement_pwa_models(problem, candidates), x0, metric, domain=dom, epsilon=0.0
        )
        heur = compute_local_heuristic_radius(
            build_procurement_nonlinear_models(problem, candidates),
            x0,
            metric,
            domain=dom,
            epsilon=0.0,
        )
        if (
            heur.certificate_type == CertificateType.HEURISTIC_ESTIMATE
            and math.isfinite(pwa.radius)
            and pwa.radius > 1e-6
        ):
            r_h = heur.radius if math.isfinite(heur.radius) else pwa.radius * 5.0
            if r_h > pwa.radius + 1e-6:
                overest_count += 1
            ratios.append(min(10.0, r_h / pwa.radius))

    # Ablation 3: Selective verification gate B5 vs no-gate B2
    b5_rows = [r for r in results if r.baseline_id == BaselineId.B5_VERITAS_SELECTIVE_ROBUST]
    b2_rows = [r for r in results if r.baseline_id == BaselineId.B2_POINT_MILP]
    b5_fail = sum(1 for r in b5_rows if r.catastrophic_failure) / max(1, len(b5_rows))
    b2_fail = sum(1 for r in b2_rows if r.catastrophic_failure) / max(1, len(b2_rows))

    # Ablation 4: CRN vs independent DES Monte Carlo variance
    crn_factor = _ablation_crn_variance(trials)

    # Suppress unused import warning cleanly using AdmissibleDomain type hint if needed
    _ = AdmissibleDomain

    return AblationReport(
        unit_scaling_hours_vs_days_exact_invariant=exact_invariant,
        unit_scaling_unscaled_relative_drift=unscaled_drift,
        certificate_overestimation_count=overest_count,
        certificate_mean_heuristic_vs_exact_ratio=round(
            float(np.mean(ratios)) if ratios else 1.0, 4
        ),
        selective_gate_b5_failure_rate=round(b5_fail, 4),
        selective_gate_nogate_failure_rate=round(b2_fail, 4),
        selective_gate_failure_reduction_abs=round(b2_fail - b5_fail, 4),
        crn_variance_reduction_factor=crn_factor,
    )

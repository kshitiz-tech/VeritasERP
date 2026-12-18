"""Stage C constrained convex QP/LP robustness solver (optimality vs. feasibility cliffs)."""

import math
from collections.abc import Sequence

import numpy as np
from numpy.typing import NDArray

from backend.domain.common import CertificateType
from backend.robustness._solvers import solve_min_norm_linear
from backend.robustness.analytical import _select_nominal_winner
from backend.robustness.metrics import AdmissibleDomain, PerturbationMetric
from backend.robustness.models import (
    AffineActionModel,
    FlipMechanism,
    PairwiseFlipResult,
    RobustnessAnalysisResult,
)


def _solve_winner_infeasibility_radius(
    winner: AffineActionModel,
    x_vec: NDArray[np.float64],
    metric: PerturbationMetric,
    dom: AdmissibleDomain,
    *,
    tol: float,
) -> tuple[float, NDArray[np.float64] | None, str | None]:
    """Find minimum-norm perturbation in D(x) violating at least one constraint of winner."""
    best_r = math.inf
    best_delta: NDArray[np.float64] | None = None
    best_label: str | None = None

    for con in winner.constraints:
        g_val = con.evaluate(x_vec)
        coeffs = np.asarray(con.coeffs, dtype=np.float64)
        # Strict violation g(x + delta) > 0 requires max_{D} c^T delta + g(x) > 0
        max_inc = dom.max_directional_increase(coeffs)
        if g_val + max_inc <= tol:
            continue

        if g_val >= -tol:
            # Nominal sits directly on the feasibility cliff (g(x) == 0) with strictly
            # feasible direction into {g > 0}: infimum radius is 0.0.
            return 0.0, np.zeros(metric.dimension, dtype=np.float64), con.label

        # inf {||delta|| : c^T delta > -g(x)} == min {||delta|| : -c^T delta <= g(x)}
        sol = solve_min_norm_linear(
            metric,
            dom,
            a_ub=(-coeffs).reshape(1, -1),
            b_ub=np.asarray([g_val], dtype=np.float64),
            tol=tol,
        )
        if sol.is_feasible and sol.delta is not None and sol.radius < best_r:
            best_r = sol.radius
            best_delta = sol.delta
            best_label = con.label

    return best_r, best_delta, best_label


def _solve_rival_win_radius(
    winner: AffineActionModel,
    rival: AffineActionModel,
    x_vec: NDArray[np.float64],
    metric: PerturbationMetric,
    dom: AdmissibleDomain,
    *,
    rival_nominally_feasible: bool,
    epsilon: float,
    tol: float,
) -> PairwiseFlipResult:
    """Solve min ||delta|| s.t. rival is feasible at x+delta and J(winner) - J(rival) >= eps."""
    j_win = winner.evaluate_cost(x_vec)
    j_riv = rival.evaluate_cost(x_vec)
    margin = j_riv - j_win

    w_win = np.asarray(winner.weights, dtype=np.float64)
    w_riv = np.asarray(rival.weights, dtype=np.float64)
    dw = w_win - w_riv
    db = winner.bias - rival.bias

    if rival_nominally_feasible and float(np.max(np.abs(dw))) <= 1e-12 and abs(db) <= 1e-12:
        return PairwiseFlipResult(
            rival_action_id=rival.action_id,
            mechanism=FlipMechanism.DEGENERATE_IDENTICAL_COST,
            radius=math.inf,
            counterfactual_delta=None,
            margin_at_nominal=margin,
            is_finite=False,
            notes="Identical cost functions; tie-breaker retains nominal winner.",
        )

    rows: list[NDArray[np.float64]] = []
    rhs: list[float] = []

    # Rival feasibility: a_j^T delta <= -g_j(x)
    for con in rival.constraints:
        c_vec = np.asarray(con.coeffs, dtype=np.float64)
        rows.append(c_vec.reshape(1, -1))
        rhs.append(-con.evaluate(x_vec))

    # Optimality / epsilon-regret flip: -dw^T delta <= (j_win - j_riv - epsilon)
    rows.append((-dw).reshape(1, -1))
    rhs.append(j_win - j_riv - epsilon)

    a_ub = np.vstack(rows)
    b_ub = np.asarray(rhs, dtype=np.float64)
    sol = solve_min_norm_linear(metric, dom, a_ub=a_ub, b_ub=b_ub, tol=tol)
    if not sol.is_feasible or sol.delta is None:
        return PairwiseFlipResult(
            rival_action_id=rival.action_id,
            mechanism=FlipMechanism.UNREACHABLE_BOUNDARY,
            radius=math.inf,
            counterfactual_delta=None,
            margin_at_nominal=margin,
            is_finite=False,
            notes=f"Rival '{rival.action_id}' cannot feasibly beat winner: {sol.notes}",
        )

    if not rival_nominally_feasible:
        mech = FlipMechanism.RIVAL_ACTIVATION
    elif sol.radius <= tol and margin <= tol:
        mech = FlipMechanism.EXACT_TIE
    else:
        mech = FlipMechanism.OPTIMALITY_FLIP

    return PairwiseFlipResult(
        rival_action_id=rival.action_id,
        mechanism=mech,
        radius=float(sol.radius),
        counterfactual_delta=tuple(float(v) for v in sol.delta),
        margin_at_nominal=margin,
        is_finite=True,
        notes=f"Constrained {mech.value} ({sol.notes})",
    )


def solve_stage_c_constrained(
    actions: Sequence[AffineActionModel],
    x: Sequence[float] | NDArray[np.float64],
    metric: PerturbationMetric,
    *,
    domain: AdmissibleDomain | None = None,
    epsilon: float = 0.0,
    tol: float = 1e-8,
) -> RobustnessAnalysisResult:
    """Compute exact Stage C constrained robustness radius (optimality + feasibility flips)."""
    if not actions:
        raise ValueError("Stage C requires at least 1 candidate action")
    if epsilon < 0.0:
        raise ValueError("epsilon must be >= 0")

    x_vec = np.asarray(x, dtype=np.float64)
    dim = metric.dimension
    if x_vec.shape != (dim,):
        raise ValueError(f"Expected state vector of length {dim}")
    dom = domain if domain is not None else AdmissibleDomain.unconstrained(dim)

    feasible = [a for a in actions if a.is_feasible(x_vec, tol=tol)]
    infeasible = [a for a in actions if not a.is_feasible(x_vec, tol=tol)]
    feasible_ids = tuple(a.action_id for a in feasible)
    infeasible_ids = tuple(a.action_id for a in infeasible)

    if not feasible:
        return RobustnessAnalysisResult(
            stage="STAGE_C_CONSTRAINED",
            selected_action_id=None,
            nominal_cost=None,
            feasible_action_ids=(),
            infeasible_action_ids=infeasible_ids,
            tied_optimal_action_ids=(),
            certificate_type=CertificateType.EXACT,
            is_certified_lower_bound=True,
            norm_type=metric.norm_type,
            radius=0.0,
            is_infinite_radius=False,
            epsilon_regret_threshold=epsilon,
            flip_mechanism=FlipMechanism.INFEASIBLE_BASE,
            scaling_description=metric.description,
            counterfactual_summary="No feasible mitigation action exists at nominal state x.",
            is_nonlinear_or_simulation=False,
            has_global_proof=True,
        )

    winner, winner_cost, tied_ids = _select_nominal_winner(feasible, x_vec, tol=tol)
    feasible_set = set(feasible_ids)

    # 1. Check infeasibility boundary of nominal winner
    r_infeas, delta_infeas, con_label = _solve_winner_infeasibility_radius(
        winner, x_vec, metric, dom, tol=tol
    )

    # 2. Check all competing actions (both nominally feasible and nominally infeasible)
    pairwise: list[PairwiseFlipResult] = []
    for rival in actions:
        if rival.action_id == winner.action_id:
            continue
        pairwise.append(
            _solve_rival_win_radius(
                winner,
                rival,
                x_vec,
                metric,
                dom,
                rival_nominally_feasible=(rival.action_id in feasible_set),
                epsilon=epsilon,
                tol=tol,
            )
        )

    if math.isfinite(r_infeas) and delta_infeas is not None:
        pairwise.append(
            PairwiseFlipResult(
                rival_action_id=winner.action_id,
                mechanism=FlipMechanism.NOMINAL_INFEASIBILITY,
                radius=float(r_infeas),
                counterfactual_delta=tuple(float(v) for v in delta_infeas),
                margin_at_nominal=0.0,
                is_finite=True,
                notes=f"Nominal winner violates constraint '{con_label}'.",
            )
        )

    finite_events = [p for p in pairwise if p.is_finite and math.isfinite(p.radius)]
    if finite_events:
        closest = min(finite_events, key=lambda p: (p.radius, p.rival_action_id))
        radius = closest.radius
        is_inf = False
        mechanism = closest.mechanism
        closest_rival = (
            None if mechanism == FlipMechanism.NOMINAL_INFEASIBILITY else closest.rival_action_id
        )
        violated_label = con_label if mechanism == FlipMechanism.NOMINAL_INFEASIBILITY else None
        cf_delta = closest.counterfactual_delta
        cf_state = (
            tuple(float(x_vec[i] + cf_delta[i]) for i in range(dim))
            if cf_delta is not None
            else None
        )
        contrib = metric.parameter_attribution(cf_delta) if cf_delta is not None else {}
        dom_param = max(contrib, key=lambda k: contrib[k]) if contrib else None
        if mechanism == FlipMechanism.NOMINAL_INFEASIBILITY:
            summary = (
                f"Action '{winner.action_id}' hits feasibility cliff '{violated_label}' at "
                f"radius {radius:.4f} ({metric.norm_type.value}); dominant driver: {dom_param}."
            )
        else:
            summary = (
                f"Action '{winner.action_id}' loses to '{closest_rival}' via {mechanism.value} "
                f"at radius {radius:.4f} ({metric.norm_type.value}); dominant driver: {dom_param}."
            )
    else:
        radius = math.inf
        is_inf = True
        has_identical = any(
            p.mechanism == FlipMechanism.DEGENERATE_IDENTICAL_COST for p in pairwise
        )
        mechanism = (
            FlipMechanism.DEGENERATE_IDENTICAL_COST
            if has_identical
            else FlipMechanism.UNREACHABLE_BOUNDARY
        )
        closest_rival = None
        violated_label = None
        cf_delta = None
        cf_state = None
        contrib = {name: 0.0 for name in metric.parameter_names}
        dom_param = None
        summary = (
            f"Action '{winner.action_id}' remains feasible and optimal across D(x) "
            f"(radius=inf, mechanism={mechanism.value})."
        )

    return RobustnessAnalysisResult(
        stage="STAGE_C_CONSTRAINED",
        selected_action_id=winner.action_id,
        nominal_cost=round(winner_cost, 6),
        feasible_action_ids=feasible_ids,
        infeasible_action_ids=infeasible_ids,
        tied_optimal_action_ids=tied_ids,
        certificate_type=CertificateType.EXACT,
        is_certified_lower_bound=True,
        norm_type=metric.norm_type,
        radius=radius,
        is_infinite_radius=is_inf,
        epsilon_regret_threshold=epsilon,
        flip_mechanism=mechanism,
        closest_rival_action_id=closest_rival,
        violated_constraint_label=violated_label,
        counterfactual_delta=cf_delta,
        counterfactual_state=cf_state,
        dominant_parameter=dom_param,
        parameter_contributions=contrib,
        chi2_coverage_probability=metric.chi2_coverage_probability(radius),
        chebyshev_coverage_lower_bound=metric.chebyshev_lower_bound(radius),
        pairwise_results=tuple(pairwise),
        scaling_description=metric.description,
        counterfactual_summary=summary,
        is_nonlinear_or_simulation=False,
        has_global_proof=True,
    )

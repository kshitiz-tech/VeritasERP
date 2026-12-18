"""Stage A & B analytical robustness solvers for affine action models."""

import math
from collections.abc import Sequence

import numpy as np
from numpy.typing import NDArray

from backend.domain.common import CertificateType
from backend.robustness._solvers import solve_min_norm_linear
from backend.robustness.metrics import AdmissibleDomain, NormType, PerturbationMetric
from backend.robustness.models import (
    AffineActionModel,
    FlipMechanism,
    PairwiseFlipResult,
    RobustnessAnalysisResult,
)


def _select_nominal_winner(
    actions: Sequence[AffineActionModel],
    x: NDArray[np.float64],
    *,
    tol: float = 1e-9,
) -> tuple[AffineActionModel, float, tuple[str, ...]]:
    """Select nominal argmin J(a; x) with deterministic (priority, action_id) tie-breaking."""
    costs = [(a.evaluate_cost(x), a.priority, a.action_id, a) for a in actions]
    costs.sort(key=lambda item: (item[0], item[1], item[2]))
    best_cost = costs[0][0]
    best_action = costs[0][3]
    tied_ids = tuple(item[2] for item in costs if abs(item[0] - best_cost) <= tol)
    return best_action, best_cost, tied_ids


def _analytical_unconstrained_step(
    dw: NDArray[np.float64],
    threshold: float,
    metric: PerturbationMetric,
    free: list[int],
) -> tuple[float, NDArray[np.float64]]:
    """Closed-form minimum-norm solution to dw^T delta >= threshold on free indices."""
    dim = metric.dimension
    delta = np.zeros(dim, dtype=np.float64)
    if threshold <= 0.0:
        return 0.0, delta

    dw_f = dw[free]
    if metric.norm_type in (NormType.L2, NormType.MAHALANOBIS):
        w_full = metric.weight_matrix()
        w_ff = w_full[np.ix_(free, free)]
        w_ff = 0.5 * (w_ff + w_ff.T)
        # Solve W_FF @ v = dw_F without explicit inversion
        v = np.linalg.solve(w_ff, dw_f)
        denom_sq = float(dw_f @ v)
        if denom_sq <= 1e-18:
            return math.inf, delta
        radius = threshold / math.sqrt(denom_sq)
        delta[free] = (threshold / denom_sq) * v
        return radius, delta

    scales_f = np.asarray([metric.scales[i] for i in free], dtype=np.float64)
    scaled_dw = scales_f * dw_f
    if metric.norm_type == NormType.L1:
        abs_scaled = np.abs(scaled_dw)
        max_idx_local = int(np.argmax(abs_scaled))
        dual = float(abs_scaled[max_idx_local])
        if dual <= 1e-15:
            return math.inf, delta
        coord = free[max_idx_local]
        delta[coord] = threshold / float(dw[coord])
        return threshold / dual, delta

    # L_inf primal -> L1 dual
    dual = float(np.sum(np.abs(scaled_dw)))
    if dual <= 1e-15:
        return math.inf, delta
    radius = threshold / dual
    for local_i, global_i in enumerate(free):
        coeff = float(dw_f[local_i])
        if abs(coeff) > 1e-15:
            delta[global_i] = math.copysign(metric.scales[global_i] * radius, coeff)
    return radius, delta


def solve_stage_a_pairwise(
    action_best: AffineActionModel,
    action_rival: AffineActionModel,
    x: Sequence[float] | NDArray[np.float64],
    metric: PerturbationMetric,
    *,
    domain: AdmissibleDomain | None = None,
    epsilon: float = 0.0,
    tol: float = 1e-9,
) -> PairwiseFlipResult:
    """Compute exact Stage A pairwise robustness radius for affine actions a_best vs a_rival.

    Handles exact ties, parallel costs, identical costs, fixed indices, and box bounds D(x).
    """
    if epsilon < 0.0:
        raise ValueError("epsilon must be >= 0")
    x_vec = np.asarray(x, dtype=np.float64)
    dim = metric.dimension
    if x_vec.shape != (dim,):
        raise ValueError(f"Expected state vector of length {dim}")
    dom = domain if domain is not None else AdmissibleDomain.unconstrained(dim)
    if dom.dimension != dim:
        raise ValueError("AdmissibleDomain dimension must match PerturbationMetric dimension")

    j_best = action_best.evaluate_cost(x_vec)
    j_rival = action_rival.evaluate_cost(x_vec)
    margin = j_rival - j_best  # >= 0 when action_best is nominal winner
    if margin < -tol:
        raise ValueError(
            f"action_best '{action_best.action_id}' ({j_best:.4f}) is strictly worse than "
            f"'{action_rival.action_id}' ({j_rival:.4f}) at nominal x"
        )
    margin = max(0.0, margin)
    threshold = margin + epsilon

    w_best = np.asarray(action_best.weights, dtype=np.float64)
    w_rival = np.asarray(action_rival.weights, dtype=np.float64)
    dw = w_best - w_rival
    db = action_best.bias - action_rival.bias

    # Mandatory degenerate case 1 & 2: zero gradient difference (parallel or identical)
    if float(np.max(np.abs(dw))) <= 1e-12:
        if abs(db) <= 1e-12:
            return PairwiseFlipResult(
                rival_action_id=action_rival.action_id,
                mechanism=FlipMechanism.DEGENERATE_IDENTICAL_COST,
                radius=math.inf,
                counterfactual_delta=None,
                margin_at_nominal=margin,
                is_finite=False,
                notes="Identical affine cost functions (w1 == w2 and b1 == b2).",
            )
        return PairwiseFlipResult(
            rival_action_id=action_rival.action_id,
            mechanism=FlipMechanism.UNREACHABLE_BOUNDARY,
            radius=math.inf,
            counterfactual_delta=None,
            margin_at_nominal=margin,
            is_finite=False,
            notes="Parallel cost functions (w1 == w2, b1 != b2); decision invariant everywhere.",
        )

    fixed_set = set(dom.fixed_indices)
    free = [i for i in range(dim) if i not in fixed_set]

    # Mandatory degenerate case 3: exact tie at nominal x (with epsilon == 0)
    if threshold <= tol:
        has_free_grad = any(abs(float(dw[i])) > 1e-12 for i in free)
        if not has_free_grad:
            return PairwiseFlipResult(
                rival_action_id=action_rival.action_id,
                mechanism=FlipMechanism.DEGENERATE_IDENTICAL_COST,
                radius=math.inf,
                counterfactual_delta=None,
                margin_at_nominal=0.0,
                is_finite=False,
                notes="Tied at x and cost difference has zero gradient along free parameters.",
            )
        return PairwiseFlipResult(
            rival_action_id=action_rival.action_id,
            mechanism=FlipMechanism.EXACT_TIE,
            radius=0.0,
            counterfactual_delta=tuple(0.0 for _ in range(dim)),
            margin_at_nominal=0.0,
            is_finite=True,
            notes="Exact nominal cost tie with non-zero free gradient; arbitrarily small flip.",
        )

    # Mandatory degenerate case 4: unreachable inside restricted polyhedral domain D(x)
    max_inc = dom.max_directional_increase(dw)
    if max_inc < threshold - tol:
        return PairwiseFlipResult(
            rival_action_id=action_rival.action_id,
            mechanism=FlipMechanism.UNREACHABLE_BOUNDARY,
            radius=math.inf,
            counterfactual_delta=None,
            margin_at_nominal=margin,
            is_finite=False,
            notes=(
                f"Max directional increase ({max_inc:.4f}) inside D(x) is below "
                f"required flip threshold ({threshold:.4f})."
            ),
        )

    radius, delta = _analytical_unconstrained_step(dw, threshold, metric, free)
    if not math.isfinite(radius):
        return PairwiseFlipResult(
            rival_action_id=action_rival.action_id,
            mechanism=FlipMechanism.UNREACHABLE_BOUNDARY,
            radius=math.inf,
            counterfactual_delta=None,
            margin_at_nominal=margin,
            is_finite=False,
            notes="Free-parameter cost difference gradient is zero.",
        )

    if dom.contains(delta, tol=tol):
        return PairwiseFlipResult(
            rival_action_id=action_rival.action_id,
            mechanism=FlipMechanism.OPTIMALITY_FLIP,
            radius=float(radius),
            counterfactual_delta=tuple(float(v) for v in delta),
            margin_at_nominal=margin,
            is_finite=True,
            notes="Exact analytical Stage A boundary.",
        )

    # Unconstrained optimum clipped by finite box bounds -> exact box-constrained LP/QP
    sol = solve_min_norm_linear(
        metric,
        dom,
        a_ub=(-dw).reshape(1, -1),
        b_ub=np.asarray([-threshold], dtype=np.float64),
        tol=tol,
    )
    if not sol.is_feasible or sol.delta is None:
        return PairwiseFlipResult(
            rival_action_id=action_rival.action_id,
            mechanism=FlipMechanism.UNREACHABLE_BOUNDARY,
            radius=math.inf,
            counterfactual_delta=None,
            margin_at_nominal=margin,
            is_finite=False,
            notes=f"Boundary unreachable within box domain D(x): {sol.notes}",
        )

    return PairwiseFlipResult(
        rival_action_id=action_rival.action_id,
        mechanism=FlipMechanism.OPTIMALITY_FLIP,
        radius=float(sol.radius),
        counterfactual_delta=tuple(float(v) for v in sol.delta),
        margin_at_nominal=margin,
        is_finite=True,
        notes="Exact box-constrained Stage A boundary.",
    )


def solve_stage_b_multi_action(
    actions: Sequence[AffineActionModel],
    x: Sequence[float] | NDArray[np.float64],
    metric: PerturbationMetric,
    *,
    domain: AdmissibleDomain | None = None,
    epsilon: float = 0.0,
    tol: float = 1e-9,
) -> RobustnessAnalysisResult:
    """Compute exact Stage B multi-action pairwise robustness radius (ignoring feasibility)."""
    if len(actions) < 2:
        raise ValueError("Stage B requires at least 2 candidate actions")
    x_vec = np.asarray(x, dtype=np.float64)
    dim = metric.dimension
    if x_vec.shape != (dim,):
        raise ValueError(f"Expected state vector of length {dim}")
    dom = domain if domain is not None else AdmissibleDomain.unconstrained(dim)

    winner, winner_cost, tied_ids = _select_nominal_winner(actions, x_vec, tol=tol)
    rivals = [a for a in actions if a.action_id != winner.action_id]

    pairwise = [
        solve_stage_a_pairwise(
            winner,
            rival,
            x_vec,
            metric,
            domain=dom,
            epsilon=epsilon,
            tol=tol,
        )
        for rival in rivals
    ]

    # Pick minimum finite radius; deterministic tie-break by rival_action_id
    finite_pairs = [p for p in pairwise if p.is_finite and math.isfinite(p.radius)]
    if finite_pairs:
        closest = min(finite_pairs, key=lambda p: (p.radius, p.rival_action_id))
        radius = closest.radius
        is_inf = False
        mechanism = closest.mechanism
        closest_rival_id: str | None = closest.rival_action_id
        cf_delta = closest.counterfactual_delta
        cf_state = (
            tuple(float(x_vec[i] + cf_delta[i]) for i in range(dim))
            if cf_delta is not None
            else None
        )
        contrib = metric.parameter_attribution(cf_delta) if cf_delta is not None else {}
        dom_param = max(contrib, key=lambda k: contrib[k]) if contrib else None
        summary = (
            f"Action '{winner.action_id}' flips to '{closest_rival_id}' at radius "
            f"{radius:.4f} ({metric.norm_type.value}); dominant driver: {dom_param}."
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
        closest_rival_id = None
        cf_delta = None
        cf_state = None
        contrib = {name: 0.0 for name in metric.parameter_names}
        dom_param = None
        summary = (
            f"Action '{winner.action_id}' is invariant across admissible domain D(x) "
            f"(radius=inf, mechanism={mechanism.value})."
        )

    return RobustnessAnalysisResult(
        stage="STAGE_B_ANALYTICAL" if len(actions) > 2 else "STAGE_A_ANALYTICAL",
        selected_action_id=winner.action_id,
        nominal_cost=round(winner_cost, 6),
        feasible_action_ids=tuple(a.action_id for a in actions),
        infeasible_action_ids=(),
        tied_optimal_action_ids=tied_ids,
        certificate_type=CertificateType.EXACT,
        is_certified_lower_bound=True,
        norm_type=metric.norm_type,
        radius=radius,
        is_infinite_radius=is_inf,
        epsilon_regret_threshold=epsilon,
        flip_mechanism=mechanism,
        closest_rival_action_id=closest_rival_id,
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

"""Stage D certified bounds vs. heuristics, Stage E regret metrics, and exact PWA solver."""

import itertools
import math
from collections.abc import Sequence

import numpy as np
from numpy.typing import NDArray
from pydantic import Field
from scipy.optimize import minimize

from backend.domain.common import CertificateType, VeritasModel
from backend.robustness._solvers import solve_min_norm_linear
from backend.robustness.constrained import solve_stage_c_constrained
from backend.robustness.metrics import AdmissibleDomain, PerturbationMetric
from backend.robustness.models import (
    AffineActionModel,
    FlipMechanism,
    LinearConstraint,
    NonlinearActionModel,
    PairwiseFlipResult,
    RobustnessAnalysisResult,
)


class HingeTerm(VeritasModel):
    """Piecewise-affine hinge penalty alpha * max(0, coeffs^T x + offset) with alpha >= 0."""

    label: str = Field(min_length=1, max_length=128)
    multiplier: float = Field(ge=0.0)
    coeffs: tuple[float, ...] = Field(min_length=1)
    offset: float

    def evaluate_argument(self, x: Sequence[float] | NDArray[np.float64]) -> float:
        vec = np.asarray(x, dtype=np.float64)
        w = np.asarray(self.coeffs, dtype=np.float64)
        return float(w @ vec + self.offset)

    def evaluate(self, x: Sequence[float] | NDArray[np.float64]) -> float:
        return self.multiplier * max(0.0, self.evaluate_argument(x))


class PiecewiseAffineActionModel(VeritasModel):
    """Action model with affine base cost, hinge terms (e.g., lateness), and linear constraints."""

    action_id: str = Field(min_length=1, max_length=64)
    title: str = Field(default="", max_length=200)
    weights: tuple[float, ...] = Field(min_length=1)
    bias: float
    hinges: tuple[HingeTerm, ...] = ()
    constraints: tuple[LinearConstraint, ...] = ()
    priority: int = 0

    def evaluate_cost(self, x: Sequence[float] | NDArray[np.float64]) -> float:
        vec = np.asarray(x, dtype=np.float64)
        w = np.asarray(self.weights, dtype=np.float64)
        base = float(w @ vec + self.bias)
        return base + sum(h.evaluate(vec) for h in self.hinges)

    def is_feasible(self, x: Sequence[float] | NDArray[np.float64], *, tol: float = 1e-8) -> bool:
        return all(con.is_satisfied(x, tol=tol) for con in self.constraints)

    def to_affine_in_regime(self, active_flags: tuple[bool, ...]) -> AffineActionModel:
        """Linearize PWA model inside a fixed hinge sign regime."""
        if len(active_flags) != len(self.hinges):
            raise ValueError("active_flags length must match hinges")
        w = np.asarray(self.weights, dtype=np.float64).copy()
        b = float(self.bias)
        extra_cons: list[LinearConstraint] = list(self.constraints)

        for hinge, is_active in zip(self.hinges, active_flags, strict=True):
            h_w = np.asarray(hinge.coeffs, dtype=np.float64)
            if is_active:
                w = w + hinge.multiplier * h_w
                b = b + hinge.multiplier * hinge.offset
                # Regime constraint: h_w^T x + offset >= 0  <=>  -h_w^T x - offset <= 0
                extra_cons.append(
                    LinearConstraint(
                        label=f"REGIME_ACTIVE:{hinge.label}",
                        coeffs=tuple(float(-v) for v in h_w),
                        offset=-hinge.offset,
                    )
                )
            else:
                # Regime constraint: h_w^T x + offset <= 0
                extra_cons.append(
                    LinearConstraint(
                        label=f"REGIME_INACTIVE:{hinge.label}",
                        coeffs=tuple(float(v) for v in h_w),
                        offset=hinge.offset,
                    )
                )
        return AffineActionModel(
            action_id=self.action_id,
            title=self.title,
            weights=tuple(float(v) for v in w),
            bias=b,
            constraints=tuple(extra_cons),
            priority=self.priority,
        )


class RegretMetrics(VeritasModel):
    """Stage E stochastic regret distribution summary under predictive perturbations."""

    nominal_winner_id: str | None
    epsilon_threshold: float = Field(ge=0.0)
    expected_regret: float = Field(ge=0.0)
    cvar_95_regret: float = Field(ge=0.0)
    max_observed_regret: float = Field(ge=0.0)
    infeasibility_probability: float = Field(ge=0.0, le=1.0)
    flip_probability: float = Field(ge=0.0, le=1.0)
    num_samples: int = Field(ge=1)
    seed: int


class StageDBoundBundle(VeritasModel):
    """Combined Stage D epistemic bundle separating certified bounds and heuristics."""

    certified_lower_bound: RobustnessAnalysisResult | None = None
    feasible_upper_bound: RobustnessAnalysisResult | None = None
    heuristic_estimate: RobustnessAnalysisResult


def _select_nonlinear_winner(
    actions: Sequence[NonlinearActionModel],
    x_vec: NDArray[np.float64],
    *,
    tol: float = 1e-8,
) -> tuple[NonlinearActionModel | None, float | None, list[NonlinearActionModel]]:
    feasible = [a for a in actions if a.is_feasible(x_vec, tol=tol)]
    if not feasible:
        return None, None, []
    scored = [(a.evaluate_cost(x_vec), a.priority, a.action_id, a) for a in feasible]
    scored.sort(key=lambda item: (item[0], item[1], item[2]))
    return scored[0][3], scored[0][0], feasible


def compute_lipschitz_lower_bound(
    actions: Sequence[NonlinearActionModel],
    x: Sequence[float] | NDArray[np.float64],
    metric: PerturbationMetric,
    *,
    epsilon: float = 0.0,
    tol: float = 1e-8,
) -> RobustnessAnalysisResult | None:
    """Compute Stage D certified lower bound r_LB = min_k (J_k - J* + eps) / (L* + L_k).

    Requires unconstrained NonlinearActionModels with explicit finite lipschitz_constant >= 0
    measured with respect to `metric.norm`. Returns None if any action has constraints or
    missing Lipschitz constant (refusing to fabricate a certified bound).
    """
    if len(actions) < 2:
        raise ValueError("Need at least 2 actions")
    if any(a.constraint_fns for a in actions):
        return None
    if any(a.lipschitz_constant is None or a.lipschitz_constant < 0.0 for a in actions):
        return None

    x_vec = np.asarray(x, dtype=np.float64)
    winner, win_cost, _ = _select_nonlinear_winner(actions, x_vec, tol=tol)
    if winner is None or win_cost is None:
        return None
    assert winner.lipschitz_constant is not None

    pairwise: list[PairwiseFlipResult] = []
    min_lb = math.inf
    closest_id: str | None = None
    for rival in actions:
        if rival.action_id == winner.action_id:
            continue
        assert rival.lipschitz_constant is not None
        margin = max(0.0, rival.evaluate_cost(x_vec) - win_cost)
        lip_sum = winner.lipschitz_constant + rival.lipschitz_constant
        r_lb = (
            math.inf
            if lip_sum <= 1e-15 and margin + epsilon > 0.0
            else ((margin + epsilon) / lip_sum if lip_sum > 1e-15 else 0.0)
        )
        pairwise.append(
            PairwiseFlipResult(
                rival_action_id=rival.action_id,
                mechanism=(
                    FlipMechanism.OPTIMALITY_FLIP
                    if math.isfinite(r_lb)
                    else FlipMechanism.UNREACHABLE_BOUNDARY
                ),
                radius=r_lb,
                counterfactual_delta=None,
                margin_at_nominal=margin,
                is_finite=math.isfinite(r_lb),
                notes=f"Lipschitz lower bound with L*+Lk={lip_sum:.4f}.",
            )
        )
        if r_lb < min_lb:
            min_lb = r_lb
            closest_id = rival.action_id

    is_inf = not math.isfinite(min_lb)
    return RobustnessAnalysisResult(
        stage="STAGE_D_LIPSCHITZ_LB",
        selected_action_id=winner.action_id,
        nominal_cost=round(win_cost, 6),
        feasible_action_ids=tuple(a.action_id for a in actions),
        infeasible_action_ids=(),
        certificate_type=CertificateType.CERTIFIED_LOWER_BOUND,
        is_certified_lower_bound=True,
        norm_type=metric.norm_type,
        radius=min_lb,
        is_infinite_radius=is_inf,
        epsilon_regret_threshold=epsilon,
        flip_mechanism=(
            FlipMechanism.UNREACHABLE_BOUNDARY if is_inf else FlipMechanism.OPTIMALITY_FLIP
        ),
        closest_rival_action_id=closest_id,
        pairwise_results=tuple(pairwise),
        scaling_description=metric.description,
        counterfactual_summary=(
            f"Certified Lipschitz safe ball radius r_LB={min_lb:.4f} around '{winner.action_id}'."
            if not is_inf
            else f"Lipschitz constants imply infinite safe radius for '{winner.action_id}'."
        ),
        is_nonlinear_or_simulation=True,
        has_global_proof=False,
    )


def search_feasible_upper_bound(
    actions: Sequence[NonlinearActionModel],
    x: Sequence[float] | NDArray[np.float64],
    metric: PerturbationMetric,
    *,
    domain: AdmissibleDomain | None = None,
    epsilon: float = 0.0,
    max_std_radius: float = 6.0,
    num_samples: int = 400,
    seed: int = 42,
    tol: float = 1e-8,
) -> RobustnessAnalysisResult | None:
    """Adversarial constructive counterexample search returning FEASIBLE_UPPER_BOUND.

    Guarantees that the returned delta lies in D(x) and actually flips the decision
    (or triggers > epsilon regret / infeasibility). Returns None if no flip is found.
    """
    x_vec = np.asarray(x, dtype=np.float64)
    dim = metric.dimension
    dom = domain if domain is not None else AdmissibleDomain.unconstrained(dim)
    winner, win_cost, _ = _select_nonlinear_winner(actions, x_vec, tol=tol)
    if winner is None or win_cost is None:
        return None

    rng = np.random.default_rng(seed)
    s_inv = np.linalg.inv(metric.scaling_matrix())
    fixed_set = set(dom.fixed_indices)

    def _is_flip(delta: NDArray[np.float64]) -> tuple[bool, FlipMechanism, str | None]:
        if not dom.contains(delta, tol=1e-7):
            return False, FlipMechanism.OPTIMALITY_FLIP, None
        x_pert = x_vec + delta
        if not winner.is_feasible(x_pert, tol=tol):
            return True, FlipMechanism.NOMINAL_INFEASIBILITY, None
        w_cost = winner.evaluate_cost(x_pert)
        for rival in actions:
            if rival.action_id == winner.action_id:
                continue
            if rival.is_feasible(x_pert, tol=tol):
                r_cost = rival.evaluate_cost(x_pert)
                if w_cost - r_cost > epsilon + tol:
                    return (
                        True,
                        (
                            FlipMechanism.REGRET_EXCEEDED
                            if epsilon > 0.0
                            else FlipMechanism.OPTIMALITY_FLIP
                        ),
                        rival.action_id,
                    )
        return False, FlipMechanism.OPTIMALITY_FLIP, None

    best_r = math.inf
    best_delta: NDArray[np.float64] | None = None
    best_mech = FlipMechanism.OPTIMALITY_FLIP
    best_rival: str | None = None

    # Include coordinate axes + random standardized directions across exponentially spaced radii
    directions: list[NDArray[np.float64]] = []
    for i in range(dim):
        if i not in fixed_set:
            e = np.zeros(dim, dtype=np.float64)
            e[i] = 1.0
            directions.append(e)
            directions.append(-e)
    for _ in range(num_samples):
        z_raw = rng.normal(0.0, 1.0, size=dim)
        d_raw = s_inv @ z_raw
        for fi in fixed_set:
            d_raw[fi] = 0.0
        nrm = metric.norm(d_raw)
        if nrm > 1e-12:
            directions.append(d_raw / nrm)

    radii_grid = np.geomspace(0.02, max_std_radius, 18)
    for d_unit in directions:
        if math.isfinite(best_r) and radii_grid[0] >= best_r:
            continue
        for rad in radii_grid:
            if rad >= best_r:
                break
            cand = d_unit * float(rad)
            # Clip candidate to box domain if needed
            for idx in range(dim):
                lo, hi = dom.lower_bounds[idx], dom.upper_bounds[idx]
                if lo is not None:
                    cand[idx] = max(lo, cand[idx])
                if hi is not None:
                    cand[idx] = min(hi, cand[idx])
            flipped, _mech, _riv_id = _is_flip(cand)
            if flipped:
                # Bisect along the ray [0, cand] to tighten constructive upper bound
                lo_t, hi_t = 0.0, 1.0
                for _ in range(18):
                    mid_t = 0.5 * (lo_t + hi_t)
                    m_flip, _, _ = _is_flip(cand * mid_t)
                    if m_flip:
                        hi_t = mid_t
                    else:
                        lo_t = mid_t
                tight_cand = cand * hi_t
                t_flip, t_mech, t_riv = _is_flip(tight_cand)
                if t_flip:
                    cand_nrm = metric.norm(tight_cand)
                    if cand_nrm < best_r:
                        best_r = cand_nrm
                        best_delta = tight_cand
                        best_mech = t_mech
                        best_rival = t_riv
                break

    if best_delta is None or not math.isfinite(best_r):
        return None

    # Local derivative-free refinement inside flip region
    def _refine_obj(d_raw: NDArray[np.float64]) -> float:
        d_chk = d_raw.copy()
        for fi in fixed_set:
            d_chk[fi] = 0.0
        flipped, _, _ = _is_flip(d_chk)
        if not flipped:
            return best_r * 10.0 + 1e3
        return metric.norm(d_chk)

    res_nm = minimize(_refine_obj, best_delta, method="Nelder-Mead", options={"maxiter": 120})
    if res_nm.x is not None:
        cand_nm = np.asarray(res_nm.x, dtype=np.float64)
        for fi in fixed_set:
            cand_nm[fi] = 0.0
        flipped_nm, mech_nm, riv_nm = _is_flip(cand_nm)
        if flipped_nm:
            nrm_nm = metric.norm(cand_nm)
            if nrm_nm < best_r:
                best_r = nrm_nm
                best_delta = cand_nm
                best_mech = mech_nm
                best_rival = riv_nm

    contrib = metric.parameter_attribution(best_delta)
    dom_param = max(contrib, key=lambda k: contrib[k]) if contrib else None
    cf_state = tuple(float(x_vec[i] + best_delta[i]) for i in range(dim))
    return RobustnessAnalysisResult(
        stage="STAGE_D_UPPER_BOUND",
        selected_action_id=winner.action_id,
        nominal_cost=round(win_cost, 6),
        feasible_action_ids=tuple(a.action_id for a in actions if a.is_feasible(x_vec, tol=tol)),
        infeasible_action_ids=tuple(
            a.action_id for a in actions if not a.is_feasible(x_vec, tol=tol)
        ),
        certificate_type=CertificateType.FEASIBLE_UPPER_BOUND,
        is_certified_lower_bound=False,
        norm_type=metric.norm_type,
        radius=best_r,
        is_infinite_radius=False,
        epsilon_regret_threshold=epsilon,
        flip_mechanism=best_mech,
        closest_rival_action_id=best_rival,
        counterfactual_delta=tuple(float(v) for v in best_delta),
        counterfactual_state=cf_state,
        dominant_parameter=dom_param,
        parameter_contributions=contrib,
        chi2_coverage_probability=metric.chi2_coverage_probability(best_r),
        chebyshev_coverage_lower_bound=metric.chebyshev_lower_bound(best_r),
        scaling_description=metric.description,
        counterfactual_summary=(
            f"Constructive counterexample at r_UB={best_r:.4f} flips '{winner.action_id}' "
            f"via {best_mech.value} (rival={best_rival})."
        ),
        is_nonlinear_or_simulation=True,
        has_global_proof=False,
    )


def compute_local_heuristic_radius(
    actions: Sequence[NonlinearActionModel],
    x: Sequence[float] | NDArray[np.float64],
    metric: PerturbationMetric,
    *,
    domain: AdmissibleDomain | None = None,
    epsilon: float = 0.0,
    fd_rel_step: float = 1e-4,
) -> RobustnessAnalysisResult:
    """Compute local finite-difference linearization explicitly tagged HEURISTIC_ESTIMATE."""
    x_vec = np.asarray(x, dtype=np.float64)
    dim = metric.dimension
    dom = domain if domain is not None else AdmissibleDomain.unconstrained(dim)

    def _approx_grad(fn: object, eval_fn: object) -> tuple[float, tuple[float, ...]]:
        del fn
        assert callable(eval_fn)
        f0 = float(eval_fn(x_vec))
        grad = np.zeros(dim, dtype=np.float64)
        for i in range(dim):
            h = fd_rel_step * metric.scales[i]
            e = np.zeros(dim, dtype=np.float64)
            e[i] = h
            f_plus = float(eval_fn(x_vec + e))
            f_minus = float(eval_fn(x_vec - e))
            grad[i] = (f_plus - f_minus) / (2.0 * h)
        bias = f0 - float(grad @ x_vec)
        return bias, tuple(float(v) for v in grad)

    affine_models: list[AffineActionModel] = []
    for a in actions:
        b, w = _approx_grad(a, a.evaluate_cost)
        lin_cons: list[LinearConstraint] = []
        for label, c_fn in a.constraint_fns:
            cb, cw = _approx_grad(c_fn, c_fn)
            lin_cons.append(LinearConstraint(label=label, coeffs=cw, offset=cb))
        affine_models.append(
            AffineActionModel(
                action_id=a.action_id,
                weights=w,
                bias=b,
                constraints=tuple(lin_cons),
                priority=a.priority,
            )
        )

    base = solve_stage_c_constrained(affine_models, x_vec, metric, domain=dom, epsilon=epsilon)
    return RobustnessAnalysisResult(
        stage="STAGE_D_HEURISTIC",
        selected_action_id=base.selected_action_id,
        nominal_cost=base.nominal_cost,
        feasible_action_ids=base.feasible_action_ids,
        infeasible_action_ids=base.infeasible_action_ids,
        tied_optimal_action_ids=base.tied_optimal_action_ids,
        certificate_type=CertificateType.HEURISTIC_ESTIMATE,
        is_certified_lower_bound=False,
        norm_type=base.norm_type,
        radius=base.radius,
        is_infinite_radius=base.is_infinite_radius,
        epsilon_regret_threshold=epsilon,
        flip_mechanism=FlipMechanism.HEURISTIC_SENSITIVITY,
        closest_rival_action_id=base.closest_rival_action_id,
        violated_constraint_label=base.violated_constraint_label,
        counterfactual_delta=base.counterfactual_delta,
        counterfactual_state=base.counterfactual_state,
        dominant_parameter=base.dominant_parameter,
        parameter_contributions=base.parameter_contributions,
        chi2_coverage_probability=base.chi2_coverage_probability,
        chebyshev_coverage_lower_bound=base.chebyshev_coverage_lower_bound,
        pairwise_results=base.pairwise_results,
        scaling_description=metric.description,
        counterfactual_summary=(
            f"Local finite-difference sensitivity estimate r_hat={base.radius:.4f} "
            "(NOT a mathematical certificate)."
        ),
        is_nonlinear_or_simulation=True,
        has_global_proof=False,
    )


def verify_nonlinear_robustness(
    actions: Sequence[NonlinearActionModel],
    x: Sequence[float] | NDArray[np.float64],
    metric: PerturbationMetric,
    *,
    domain: AdmissibleDomain | None = None,
    epsilon: float = 0.0,
    seed: int = 42,
) -> StageDBoundBundle:
    """Compute Stage D epistemic bundle: Lipschitz LB (if valid), constructive UB, and heuristic."""
    lb = compute_lipschitz_lower_bound(actions, x, metric, epsilon=epsilon)
    ub = search_feasible_upper_bound(actions, x, metric, domain=domain, epsilon=epsilon, seed=seed)
    heur = compute_local_heuristic_radius(actions, x, metric, domain=domain, epsilon=epsilon)
    return StageDBoundBundle(
        certified_lower_bound=lb,
        feasible_upper_bound=ub,
        heuristic_estimate=heur,
    )


def solve_pwa_hinge_exact(
    actions: Sequence[PiecewiseAffineActionModel],
    x: Sequence[float] | NDArray[np.float64],
    metric: PerturbationMetric,
    *,
    domain: AdmissibleDomain | None = None,
    epsilon: float = 0.0,
    max_regimes_per_pair: int = 256,
    tol: float = 1e-8,
) -> RobustnessAnalysisResult:
    """Exact Stage D/E constrained robustness over PWA hinge models via regime enumeration."""
    if not actions:
        raise ValueError("Need at least 1 action")
    x_vec = np.asarray(x, dtype=np.float64)
    dim = metric.dimension
    dom = domain if domain is not None else AdmissibleDomain.unconstrained(dim)

    feasible = [a for a in actions if a.is_feasible(x_vec, tol=tol)]
    infeasible = [a for a in actions if not a.is_feasible(x_vec, tol=tol)]
    if not feasible:
        return RobustnessAnalysisResult(
            stage="STAGE_D_PWA_EXACT",
            selected_action_id=None,
            nominal_cost=None,
            feasible_action_ids=(),
            infeasible_action_ids=tuple(a.action_id for a in infeasible),
            certificate_type=CertificateType.EXACT,
            is_certified_lower_bound=True,
            norm_type=metric.norm_type,
            radius=0.0,
            epsilon_regret_threshold=epsilon,
            flip_mechanism=FlipMechanism.INFEASIBLE_BASE,
            scaling_description=metric.description,
            counterfactual_summary="No feasible PWA action at nominal state x.",
            is_nonlinear_or_simulation=True,
            has_global_proof=True,
        )

    scored = [(a.evaluate_cost(x_vec), a.priority, a.action_id, a) for a in feasible]
    scored.sort(key=lambda item: (item[0], item[1], item[2]))
    winner = scored[0][3]
    win_cost = scored[0][0]
    tied_ids = tuple(item[2] for item in scored if abs(item[0] - win_cost) <= tol)

    # 1. Check winner infeasibility across linear constraints directly
    winner_nominal_flags = tuple(h.evaluate_argument(x_vec) >= 0.0 for h in winner.hinges)
    winner_affine_base = winner.to_affine_in_regime(winner_nominal_flags)
    # Remove regime constraints when checking global constraint violation of winner
    winner_constraints_only = AffineActionModel(
        action_id=winner.action_id,
        weights=winner.weights,
        bias=winner.bias,
        constraints=winner.constraints,
        priority=winner.priority,
    )

    best_r = math.inf
    best_mech = FlipMechanism.UNREACHABLE_BOUNDARY
    best_rival: str | None = None
    best_con_label: str | None = None
    best_delta: NDArray[np.float64] | None = None

    # Check winner infeasibility using Stage C on single winner
    win_only_res = solve_stage_c_constrained(
        [winner_constraints_only], x_vec, metric, domain=dom, epsilon=epsilon, tol=tol
    )
    if not win_only_res.is_infinite_radius and win_only_res.counterfactual_delta is not None:
        best_r = win_only_res.radius
        best_mech = FlipMechanism.NOMINAL_INFEASIBILITY
        best_con_label = win_only_res.violated_constraint_label
        best_delta = np.asarray(win_only_res.counterfactual_delta, dtype=np.float64)

    # 2. Enumerate active hinge sign combinations for (winner, rival) pairs
    del winner_affine_base
    for rival in actions:
        if rival.action_id == winner.action_id:
            continue
        n_hinges_pair = len(winner.hinges) + len(rival.hinges)
        if 2**n_hinges_pair > max_regimes_per_pair:
            raise ValueError(
                f"Hinge regime count 2^{n_hinges_pair} exceeds "
                f"max_regimes_per_pair={max_regimes_per_pair}"
            )
        for win_flags in itertools.product((False, True), repeat=len(winner.hinges)):
            w_lin = winner.to_affine_in_regime(win_flags)
            for riv_flags in itertools.product((False, True), repeat=len(rival.hinges)):
                r_lin = rival.to_affine_in_regime(riv_flags)
                # Solve min ||delta|| s.t. w_lin & r_lin regime constraints + r_lin feasible +
                # J_w(x+delta) - J_r(x+delta) >= epsilon
                rows: list[NDArray[np.float64]] = []
                rhs: list[float] = []
                for con in w_lin.constraints:
                    if con.label.startswith("REGIME_"):
                        rows.append(np.asarray(con.coeffs, dtype=np.float64).reshape(1, -1))
                        rhs.append(-con.evaluate(x_vec))
                for con in r_lin.constraints:
                    rows.append(np.asarray(con.coeffs, dtype=np.float64).reshape(1, -1))
                    rhs.append(-con.evaluate(x_vec))
                dw = np.asarray(w_lin.weights, dtype=np.float64) - np.asarray(
                    r_lin.weights, dtype=np.float64
                )
                if (
                    epsilon <= tol
                    and rival.is_feasible(x_vec, tol=tol)
                    and float(np.max(np.abs(dw))) <= 1e-12
                    and abs(w_lin.bias - r_lin.bias) <= 1e-12
                ):
                    continue
                rows.append((-dw).reshape(1, -1))
                rhs.append(w_lin.evaluate_cost(x_vec) - r_lin.evaluate_cost(x_vec) - epsilon)

                sol = solve_min_norm_linear(
                    metric,
                    dom,
                    a_ub=np.vstack(rows),
                    b_ub=np.asarray(rhs, dtype=np.float64),
                    tol=tol,
                )
                if sol.is_feasible and sol.delta is not None and sol.radius < best_r:
                    best_r = sol.radius
                    best_delta = sol.delta
                    best_rival = rival.action_id
                    best_con_label = None
                    best_mech = (
                        FlipMechanism.RIVAL_ACTIVATION
                        if not rival.is_feasible(x_vec, tol=tol)
                        else (
                            FlipMechanism.REGRET_EXCEEDED
                            if epsilon > 0.0
                            else FlipMechanism.OPTIMALITY_FLIP
                        )
                    )

    is_inf = not math.isfinite(best_r)
    contrib = metric.parameter_attribution(best_delta) if best_delta is not None else {}
    dom_param = max(contrib, key=lambda k: contrib[k]) if contrib else None
    cf_delta = tuple(float(v) for v in best_delta) if best_delta is not None else None
    cf_state = (
        tuple(float(x_vec[i] + best_delta[i]) for i in range(dim))
        if best_delta is not None
        else None
    )

    return RobustnessAnalysisResult(
        stage="STAGE_D_PWA_EXACT",
        selected_action_id=winner.action_id,
        nominal_cost=round(win_cost, 6),
        feasible_action_ids=tuple(a.action_id for a in feasible),
        infeasible_action_ids=tuple(a.action_id for a in infeasible),
        tied_optimal_action_ids=tied_ids,
        certificate_type=CertificateType.EXACT,
        is_certified_lower_bound=True,
        norm_type=metric.norm_type,
        radius=best_r,
        is_infinite_radius=is_inf,
        epsilon_regret_threshold=epsilon,
        flip_mechanism=best_mech,
        closest_rival_action_id=best_rival,
        violated_constraint_label=best_con_label,
        counterfactual_delta=cf_delta,
        counterfactual_state=cf_state,
        dominant_parameter=dom_param,
        parameter_contributions=contrib,
        chi2_coverage_probability=metric.chi2_coverage_probability(best_r),
        chebyshev_coverage_lower_bound=metric.chebyshev_lower_bound(best_r),
        scaling_description=metric.description,
        counterfactual_summary=(
            f"Exact PWA regime enumeration radius r*={best_r:.4f} ({best_mech.value})."
            if not is_inf
            else f"PWA action '{winner.action_id}' invariant across all hinge regimes."
        ),
        is_nonlinear_or_simulation=True,
        has_global_proof=True,
    )


def compute_regret_metrics(
    actions: Sequence[AffineActionModel | PiecewiseAffineActionModel | NonlinearActionModel],
    x: Sequence[float] | NDArray[np.float64],
    metric: PerturbationMetric,
    *,
    domain: AdmissibleDomain | None = None,
    epsilon: float = 0.0,
    fallback_penalty: float = 1e6,
    num_samples: int = 500,
    seed: int = 42,
    tol: float = 1e-8,
) -> RegretMetrics:
    """Estimate Expected Regret and CVaR_0.95(Regret) under predictive noise distribution."""
    if num_samples < 1:
        raise ValueError("num_samples must be >= 1")
    x_vec = np.asarray(x, dtype=np.float64)
    dim = metric.dimension
    dom = domain if domain is not None else AdmissibleDomain.unconstrained(dim)

    feasible_nom = [a for a in actions if a.is_feasible(x_vec, tol=tol)]
    if not feasible_nom:
        return RegretMetrics(
            nominal_winner_id=None,
            epsilon_threshold=epsilon,
            expected_regret=fallback_penalty,
            cvar_95_regret=fallback_penalty,
            max_observed_regret=fallback_penalty,
            infeasibility_probability=1.0,
            flip_probability=1.0,
            num_samples=num_samples,
            seed=seed,
        )

    scored = [(a.evaluate_cost(x_vec), a.priority, a.action_id, a) for a in feasible_nom]
    scored.sort(key=lambda item: (item[0], item[1], item[2]))
    winner = scored[0][3]

    cov = metric.inverse_weight_matrix()
    rng = np.random.default_rng(seed)
    draws = rng.multivariate_normal(np.zeros(dim, dtype=np.float64), cov, size=num_samples)
    fixed_set = set(dom.fixed_indices)

    regrets = np.zeros(num_samples, dtype=np.float64)
    infeas_count = 0
    flip_count = 0

    for i in range(num_samples):
        delta = draws[i].copy()
        for fi in fixed_set:
            delta[fi] = 0.0
        for idx in range(dim):
            lo, hi = dom.lower_bounds[idx], dom.upper_bounds[idx]
            if lo is not None:
                delta[idx] = max(lo, delta[idx])
            if hi is not None:
                delta[idx] = min(hi, delta[idx])

        x_p = x_vec + delta
        feas_p = [a for a in actions if a.is_feasible(x_p, tol=tol)]
        if not winner.is_feasible(x_p, tol=tol):
            infeas_count += 1
            flip_count += 1
            regrets[i] = fallback_penalty
            continue
        w_cost = winner.evaluate_cost(x_p)
        best_cost_p = min(a.evaluate_cost(x_p) for a in feas_p)
        reg = max(0.0, w_cost - best_cost_p)
        regrets[i] = reg
        if reg > epsilon + tol:
            flip_count += 1

    tail_count = max(1, math.ceil(0.05 * num_samples))
    cvar_95 = float(np.mean(np.sort(regrets)[-tail_count:]))
    return RegretMetrics(
        nominal_winner_id=winner.action_id,
        epsilon_threshold=epsilon,
        expected_regret=round(float(np.mean(regrets)), 6),
        cvar_95_regret=round(cvar_95, 6),
        max_observed_regret=round(float(np.max(regrets)), 6),
        infeasibility_probability=round(infeas_count / num_samples, 6),
        flip_probability=round(flip_count / num_samples, 6),
        num_samples=num_samples,
        seed=seed,
    )

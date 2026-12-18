"""Shared exact LP/QP convex norm-minimization solvers over linear constraints."""

import math
from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray
from scipy.optimize import OptimizeResult, linprog, minimize

from backend.robustness.metrics import AdmissibleDomain, NormType, PerturbationMetric


@dataclass(frozen=True)
class ConvexMinNormSolution:
    """Result of minimizing ||delta||_{S,p} over linear inequalities and AdmissibleDomain."""

    is_feasible: bool
    radius: float
    delta: NDArray[np.float64] | None
    notes: str = ""


def _free_indices(domain: AdmissibleDomain) -> list[int]:
    fixed = set(domain.fixed_indices)
    return [i for i in range(domain.dimension) if i not in fixed]


def solve_min_norm_linear(
    metric: PerturbationMetric,
    domain: AdmissibleDomain,
    *,
    a_ub: NDArray[np.float64],
    b_ub: NDArray[np.float64],
    tol: float = 1e-8,
) -> ConvexMinNormSolution:
    """Solve min ||delta||_{S,p} subject to a_ub @ delta <= b_ub and delta in domain.

    Supports L1 (exact LP), LINF (exact LP), L2 and MAHALANOBIS (strictly convex QP).
    """
    dim = metric.dimension
    if domain.dimension != dim:
        raise ValueError("AdmissibleDomain dimension must match PerturbationMetric dimension")

    if a_ub.size == 0:
        # No linear constraints; delta=0 is in domain and attains norm 0.
        return ConvexMinNormSolution(
            is_feasible=True,
            radius=0.0,
            delta=np.zeros(dim, dtype=np.float64),
            notes="Origin is feasible with zero perturbation.",
        )

    if np.all(b_ub >= -tol):
        return ConvexMinNormSolution(
            is_feasible=True,
            radius=0.0,
            delta=np.zeros(dim, dtype=np.float64),
            notes="Origin satisfies all constraints.",
        )

    free = _free_indices(domain)
    if not free:
        # All variables fixed to 0, yet at least one constraint violated at 0.
        return ConvexMinNormSolution(
            is_feasible=False,
            radius=math.inf,
            delta=None,
            notes="All parameters are fixed and origin violates constraints.",
        )

    a_f = a_ub[:, free]
    bounds_f = [(domain.lower_bounds[i], domain.upper_bounds[i]) for i in free]

    if metric.norm_type == NormType.L1:
        return _solve_l1_lp(dim, free, metric, a_f, b_ub, bounds_f, tol=tol)
    if metric.norm_type == NormType.LINF:
        return _solve_linf_lp(dim, free, metric, a_f, b_ub, bounds_f, tol=tol)
    return _solve_quadratic_qp(dim, free, metric, a_f, b_ub, bounds_f, tol=tol)


def _solve_l1_lp(
    dim: int,
    free: list[int],
    metric: PerturbationMetric,
    a_f: NDArray[np.float64],
    b_ub: NDArray[np.float64],
    bounds_f: list[tuple[float | None, float | None]],
    *,
    tol: float,
) -> ConvexMinNormSolution:
    k = len(free)
    m = a_f.shape[0]
    scales_f = np.asarray([metric.scales[i] for i in free], dtype=np.float64)

    # Variables: [delta_free (k), t_abs (k)] minimizing sum(t_abs)
    c = np.concatenate([np.zeros(k, dtype=np.float64), np.ones(k, dtype=np.float64)])
    rows: list[NDArray[np.float64]] = []
    rhs: list[float] = []

    if m > 0:
        rows.append(np.hstack([a_f, np.zeros((m, k), dtype=np.float64)]))
        rhs.extend(b_ub.tolist())

    # delta_i / s_i - t_i <= 0 and -delta_i / s_i - t_i <= 0
    inv_s = np.diag(1.0 / scales_f)
    eye_k = np.eye(k, dtype=np.float64)
    rows.append(np.hstack([inv_s, -eye_k]))
    rhs.extend([0.0] * k)
    rows.append(np.hstack([-inv_s, -eye_k]))
    rhs.extend([0.0] * k)

    a_lp = np.vstack(rows)
    b_lp = np.asarray(rhs, dtype=np.float64)
    lp_bounds = bounds_f + [(0.0, None)] * k

    res = linprog(c, A_ub=a_lp, b_ub=b_lp, bounds=lp_bounds, method="highs")
    if not res.success or res.x is None:
        return ConvexMinNormSolution(
            is_feasible=False,
            radius=math.inf,
            delta=None,
            notes=f"HiGHS L1 LP status: {res.message}",
        )

    delta_full = np.zeros(dim, dtype=np.float64)
    delta_full[free] = res.x[:k]
    if np.any(a_f @ delta_full[free] - b_ub > tol * 10.0):
        return ConvexMinNormSolution(
            is_feasible=False,
            radius=math.inf,
            delta=None,
            notes="L1 LP failed feasibility tolerance check.",
        )
    return ConvexMinNormSolution(
        is_feasible=True,
        radius=metric.norm(delta_full),
        delta=delta_full,
        notes="Exact HiGHS L1 LP optimum.",
    )


def _solve_linf_lp(
    dim: int,
    free: list[int],
    metric: PerturbationMetric,
    a_f: NDArray[np.float64],
    b_ub: NDArray[np.float64],
    bounds_f: list[tuple[float | None, float | None]],
    *,
    tol: float,
) -> ConvexMinNormSolution:
    k = len(free)
    m = a_f.shape[0]
    scales_f = np.asarray([metric.scales[i] for i in free], dtype=np.float64)

    # Variables: [delta_free (k), t (1)] minimizing t
    c = np.concatenate([np.zeros(k, dtype=np.float64), np.ones(1, dtype=np.float64)])
    rows: list[NDArray[np.float64]] = []
    rhs: list[float] = []

    if m > 0:
        rows.append(np.hstack([a_f, np.zeros((m, 1), dtype=np.float64)]))
        rhs.extend(b_ub.tolist())

    inv_s = np.diag(1.0 / scales_f)
    ones_col = np.ones((k, 1), dtype=np.float64)
    rows.append(np.hstack([inv_s, -ones_col]))
    rhs.extend([0.0] * k)
    rows.append(np.hstack([-inv_s, -ones_col]))
    rhs.extend([0.0] * k)

    a_lp = np.vstack(rows)
    b_lp = np.asarray(rhs, dtype=np.float64)
    lp_bounds = [*bounds_f, (0.0, None)]

    res = linprog(c, A_ub=a_lp, b_ub=b_lp, bounds=lp_bounds, method="highs")
    if not res.success or res.x is None:
        return ConvexMinNormSolution(
            is_feasible=False,
            radius=math.inf,
            delta=None,
            notes=f"HiGHS LINF LP status: {res.message}",
        )

    delta_full = np.zeros(dim, dtype=np.float64)
    delta_full[free] = res.x[:k]
    if np.any(a_f @ delta_full[free] - b_ub > tol * 10.0):
        return ConvexMinNormSolution(
            is_feasible=False,
            radius=math.inf,
            delta=None,
            notes="LINF LP failed feasibility tolerance check.",
        )
    return ConvexMinNormSolution(
        is_feasible=True,
        radius=metric.norm(delta_full),
        delta=delta_full,
        notes="Exact HiGHS LINF LP optimum.",
    )


def _solve_quadratic_qp(
    dim: int,
    free: list[int],
    metric: PerturbationMetric,
    a_f: NDArray[np.float64],
    b_ub: NDArray[np.float64],
    bounds_f: list[tuple[float | None, float | None]],
    *,
    tol: float,
) -> ConvexMinNormSolution:
    k = len(free)
    w_full = metric.weight_matrix()
    w_ff = w_full[np.ix_(free, free)]
    w_ff = 0.5 * (w_ff + w_ff.T)

    # First check exact LP feasibility and obtain a feasible warm-start x0
    feas_res = linprog(
        np.zeros(k, dtype=np.float64),
        A_ub=a_f,
        b_ub=b_ub,
        bounds=bounds_f,
        method="highs",
    )
    if not feas_res.success or feas_res.x is None:
        return ConvexMinNormSolution(
            is_feasible=False,
            radius=math.inf,
            delta=None,
            notes=f"Linear constraints infeasible over domain: {feas_res.message}",
        )

    # Transform to isotropic z = L.T @ delta_free so ||delta_free||_W^2 = ||z||_2^2
    chol_l = np.linalg.cholesky(w_ff)
    s_f = chol_l.T  # upper-triangular: s_f.T @ s_f = w_ff
    s_f_inv = np.linalg.inv(s_f)

    # Also compute a small-L1 feasible initial point to avoid huge warm-start norm
    l1_init = _solve_l1_lp(dim, free, metric, a_f, b_ub, bounds_f, tol=tol)
    x0_phys = (
        l1_init.delta[free] if (l1_init.is_feasible and l1_init.delta is not None) else feas_res.x
    )
    z0 = (s_f @ x0_phys).astype(np.float64)

    # Combine linear constraints and box bounds into linear inequalities in z:
    # A_z @ z <= b_z
    rows: list[NDArray[np.float64]] = [a_f @ s_f_inv]
    rhs: list[float] = b_ub.tolist()
    for j, (lo, hi) in enumerate(bounds_f):
        row_s = s_f_inv[j, :]
        if hi is not None:
            rows.append(row_s.reshape(1, -1))
            rhs.append(float(hi))
        if lo is not None:
            rows.append((-row_s).reshape(1, -1))
            rhs.append(float(-lo))

    a_z = np.vstack(rows)
    b_z = np.asarray(rhs, dtype=np.float64)

    def obj_fn(z: NDArray[np.float64]) -> float:
        return 0.5 * float(z @ z)

    def jac_fn(z: NDArray[np.float64]) -> NDArray[np.float64]:
        return z

    # SLSQP expects inequality constraint fun(z) >= 0, i.e. b_z - a_z @ z >= 0
    slsqp_con = {
        "type": "ineq",
        "fun": lambda z: b_z - a_z @ z,
        "jac": lambda _z: -a_z,
    }
    res_slsqp: OptimizeResult = minimize(
        obj_fn,
        z0,
        jac=jac_fn,
        constraints=[slsqp_con],
        method="SLSQP",
        options={"ftol": 1e-12, "maxiter": 500},
    )

    candidates: list[NDArray[np.float64]] = []
    for cand_z in (res_slsqp.x, z0):
        if cand_z is not None and np.all(a_z @ cand_z - b_z <= tol * 10.0):
            candidates.append(np.asarray(cand_z, dtype=np.float64))

    # Refine with trust-constr if SLSQP did not report success or for high-precision check
    if not res_slsqp.success or not candidates:
        from scipy.optimize import LinearConstraint as SciPyLinearConstraint

        lin_con = SciPyLinearConstraint(a_z, -np.inf, b_z)
        res_tc: OptimizeResult = minimize(
            obj_fn,
            z0,
            jac=jac_fn,
            hess=lambda _z: np.eye(k, dtype=np.float64),
            constraints=[lin_con],
            method="trust-constr",
            options={"gtol": 1e-10, "xtol": 1e-10, "maxiter": 500},
        )
        if res_tc.x is not None and np.all(a_z @ res_tc.x - b_z <= tol * 10.0):
            candidates.append(np.asarray(res_tc.x, dtype=np.float64))

    if not candidates:
        return ConvexMinNormSolution(
            is_feasible=False,
            radius=math.inf,
            delta=None,
            notes="QP solver could not satisfy feasibility within tolerance.",
        )

    best_z = min(candidates, key=lambda z: float(z @ z))
    delta_full = np.zeros(dim, dtype=np.float64)
    delta_full[free] = s_f_inv @ best_z
    # Snap tiny boundary overshoot on box constraints inside tolerance
    for i, (lo, hi) in zip(free, bounds_f, strict=True):
        if lo is not None and delta_full[i] < lo and delta_full[i] >= lo - tol * 10.0:
            delta_full[i] = lo
        if hi is not None and delta_full[i] > hi and delta_full[i] <= hi + tol * 10.0:
            delta_full[i] = hi

    return ConvexMinNormSolution(
        is_feasible=True,
        radius=metric.norm(delta_full),
        delta=delta_full,
        notes="Strictly convex isotropic QP optimum.",
    )

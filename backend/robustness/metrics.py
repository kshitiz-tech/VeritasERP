"""Unit-consistent perturbation metrics and admissible parameter domains."""

import math
from collections.abc import Sequence
from enum import StrEnum

import numpy as np
from numpy.typing import NDArray
from pydantic import Field, model_validator
from scipy.stats import chi2

from backend.domain.common import VeritasModel


class NormType(StrEnum):
    """Supported standardized perturbation norm families."""

    L1 = "L1"
    L2 = "L2"
    LINF = "LINF"
    MAHALANOBIS = "MAHALANOBIS"


class PerturbationMetric(VeritasModel):
    """Dimensionless unit-scaled perturbation metric ||S * delta||_p or ||delta||_{Sigma^-1}.

    Enforces AGENTS.md 4.3: parameters with incompatible physical units (days, USD, units)
    must never be combined in an unscaled Euclidean norm. Every parameter carries an explicit
    unit and strictly positive scale s_i (or covariance matrix Sigma > 0).
    """

    parameter_names: tuple[str, ...] = Field(min_length=1)
    units_map: dict[str, str]
    norm_type: NormType = NormType.L2
    scales: tuple[float, ...] = ()
    covariance_matrix: tuple[tuple[float, ...], ...] | None = None
    description: str = Field(default="Standardized dimensionless perturbation norm", max_length=256)

    @model_validator(mode="after")
    def validate_metric(self) -> "PerturbationMetric":
        """Validate dimension consistency, unit mapping, positive scales, and SPD covariance."""
        dim = len(self.parameter_names)
        if len(set(self.parameter_names)) != dim:
            raise ValueError("parameter_names must not contain duplicates")
        for name in self.parameter_names:
            if name not in self.units_map or not self.units_map[name].strip():
                raise ValueError(f"Missing physical unit in units_map for parameter '{name}'")

        if self.norm_type == NormType.MAHALANOBIS:
            if self.covariance_matrix is None:
                raise ValueError("MAHALANOBIS metric requires covariance_matrix")
            if len(self.covariance_matrix) != dim or any(
                len(row) != dim for row in self.covariance_matrix
            ):
                raise ValueError(f"covariance_matrix must have shape ({dim}, {dim})")
            cov = np.asarray(self.covariance_matrix, dtype=np.float64)
            if not np.allclose(cov, cov.T, atol=1e-10):
                raise ValueError("covariance_matrix must be symmetric")
            try:
                np.linalg.cholesky(cov)
            except np.linalg.LinAlgError as exc:
                raise ValueError("covariance_matrix must be strictly positive definite") from exc
            if not self.scales:
                diag_stds = tuple(float(math.sqrt(cov[i, i])) for i in range(dim))
                object.__setattr__(self, "scales", diag_stds)
        else:
            if len(self.scales) != dim:
                raise ValueError(
                    f"scales length ({len(self.scales)}) must match parameter_names ({dim})"
                )
            if any(s <= 0.0 or not math.isfinite(s) for s in self.scales):
                raise ValueError("All scaling factors s_i must be finite and strictly > 0")
        return self

    @property
    def dimension(self) -> int:
        """Number of uncertain parameters in the perturbation space."""
        return len(self.parameter_names)

    def scaling_matrix(self) -> NDArray[np.float64]:
        """Return invertible matrix S mapping physical delta -> dimensionless z = S @ delta.

        For diagonal norms: S = diag(1 / s_i).
        For Mahalanobis: W = Sigma^-1 = L_inv.T @ L_inv, so S = cholesky(Sigma^-1).T gives
        ||S @ delta||_2^2 = delta.T @ Sigma^-1 @ delta.
        """
        if self.norm_type == NormType.MAHALANOBIS:
            assert self.covariance_matrix is not None
            cov = np.asarray(self.covariance_matrix, dtype=np.float64)
            inv_cov = np.linalg.inv(cov)
            inv_cov = 0.5 * (inv_cov + inv_cov.T)
            chol_w = np.linalg.cholesky(inv_cov)
            return chol_w.T.astype(np.float64)
        return np.diag(np.asarray([1.0 / s for s in self.scales], dtype=np.float64))

    def weight_matrix(self) -> NDArray[np.float64]:
        """Return symmetric positive-definite W = S^T S (or Sigma^-1 for Mahalanobis)."""
        if self.norm_type == NormType.MAHALANOBIS:
            assert self.covariance_matrix is not None
            cov = np.asarray(self.covariance_matrix, dtype=np.float64)
            inv_cov = np.linalg.inv(cov)
            return (0.5 * (inv_cov + inv_cov.T)).astype(np.float64)
        return np.diag(np.asarray([1.0 / (s * s) for s in self.scales], dtype=np.float64))

    def inverse_weight_matrix(self) -> NDArray[np.float64]:
        """Return W^-1 (Sigma for Mahalanobis, diag(s_i^2) for weighted L2)."""
        if self.norm_type == NormType.MAHALANOBIS:
            assert self.covariance_matrix is not None
            return np.asarray(self.covariance_matrix, dtype=np.float64)
        return np.diag(np.asarray([s * s for s in self.scales], dtype=np.float64))

    def standardize(self, delta: Sequence[float] | NDArray[np.float64]) -> NDArray[np.float64]:
        """Transform physical perturbation delta into dimensionless standardized vector."""
        vec = np.asarray(delta, dtype=np.float64)
        if vec.shape != (self.dimension,):
            raise ValueError(f"Expected perturbation vector of length {self.dimension}")
        return (self.scaling_matrix() @ vec).astype(np.float64)

    def norm(self, delta: Sequence[float] | NDArray[np.float64]) -> float:
        """Evaluate dimensionless perturbation magnitude ||delta||_{S,p}."""
        z = self.standardize(delta)
        if self.norm_type == NormType.L1:
            return float(np.sum(np.abs(z)))
        if self.norm_type == NormType.LINF:
            return float(np.max(np.abs(z)))
        return float(np.linalg.norm(z, ord=2))

    def dual_norm(self, grad: Sequence[float] | NDArray[np.float64]) -> float:
        """Evaluate dual norm ||S^{-T} grad||_q where 1/p + 1/q = 1.

        For diagonal S: (S^{-T} grad)_i = s_i * grad_i.
        - L1 primal -> L_inf dual: max_i |s_i * grad_i|
        - L_inf primal -> L1 dual: sum_i |s_i * grad_i|
        - L2 primal -> L2 dual: sqrt(sum_i (s_i * grad_i)^2)
        - Mahalanobis -> sqrt(grad^T Sigma grad)
        """
        g = np.asarray(grad, dtype=np.float64)
        if g.shape != (self.dimension,):
            raise ValueError(f"Expected gradient vector of length {self.dimension}")
        if self.norm_type == NormType.MAHALANOBIS:
            w_inv = self.inverse_weight_matrix()
            val = float(g @ w_inv @ g)
            return math.sqrt(max(0.0, val))
        scaled_g = np.asarray(self.scales, dtype=np.float64) * g
        if self.norm_type == NormType.L1:
            return float(np.max(np.abs(scaled_g)))
        if self.norm_type == NormType.LINF:
            return float(np.sum(np.abs(scaled_g)))
        return float(np.linalg.norm(scaled_g, ord=2))

    def chi2_coverage_probability(self, radius: float) -> float | None:
        """For Mahalanobis norm under Gaussian noise, return P(||delta||_{Sigma^-1} <= r)."""
        if self.norm_type != NormType.MAHALANOBIS:
            return None
        if not math.isfinite(radius):
            return 1.0
        if radius <= 0.0:
            return 0.0
        return float(chi2.cdf(radius * radius, df=self.dimension))

    def chebyshev_lower_bound(self, radius: float) -> float:
        """Distribution-free Markov/Chebyshev coverage lower bound 1 - d / r^2 (clipped >= 0)."""
        if not math.isfinite(radius):
            return 1.0
        if radius <= 0.0:
            return 0.0
        return max(0.0, 1.0 - self.dimension / (radius * radius))

    def rescale_parameter(
        self,
        param_name: str,
        *,
        factor: float,
        new_unit: str,
    ) -> "PerturbationMetric":
        """Return an equivalent metric after converting param_name by `x_new = factor * x_old`.

        Example: converting days -> hours uses factor=24.0, new_unit="hours".
        """
        if factor <= 0.0 or not math.isfinite(factor):
            raise ValueError("factor must be finite and > 0")
        if param_name not in self.parameter_names:
            raise ValueError(f"Unknown parameter '{param_name}'")
        idx = self.parameter_names.index(param_name)
        new_units = dict(self.units_map)
        new_units[param_name] = new_unit
        new_scales = list(self.scales)
        new_scales[idx] = new_scales[idx] * factor

        new_cov: tuple[tuple[float, ...], ...] | None = None
        if self.covariance_matrix is not None:
            cov = np.asarray(self.covariance_matrix, dtype=np.float64)
            scale_vec = np.ones(self.dimension, dtype=np.float64)
            scale_vec[idx] = factor
            cov_scaled = np.diag(scale_vec) @ cov @ np.diag(scale_vec)
            new_cov = tuple(tuple(float(v) for v in row) for row in cov_scaled)

        return PerturbationMetric(
            parameter_names=self.parameter_names,
            units_map=new_units,
            norm_type=self.norm_type,
            scales=tuple(new_scales),
            covariance_matrix=new_cov,
            description=self.description,
        )

    def parameter_attribution(
        self, delta: Sequence[float] | NDArray[np.float64]
    ) -> dict[str, float]:
        """Compute normalized per-parameter contribution shares summing to 1.0 (or 0 if zero)."""
        z = np.abs(self.standardize(delta))
        weights = z * z if self.norm_type in (NormType.L2, NormType.MAHALANOBIS) else z
        total = float(np.sum(weights))
        if total <= 1e-15:
            return {name: 0.0 for name in self.parameter_names}
        return {
            name: round(float(weights[i] / total), 6) for i, name in enumerate(self.parameter_names)
        }


class AdmissibleDomain(VeritasModel):
    """Box and fixed-parameter domain D(x) = {delta : lb <= delta <= ub, delta_i=0 on fixed}."""

    dimension: int = Field(ge=1)
    lower_bounds: tuple[float | None, ...] = ()
    upper_bounds: tuple[float | None, ...] = ()
    fixed_indices: tuple[int, ...] = ()

    @model_validator(mode="after")
    def validate_domain(self) -> "AdmissibleDomain":
        """Normalize empty bound tuples and validate bound ordering lb <= 0 <= ub."""
        lb = self.lower_bounds if self.lower_bounds else (None,) * self.dimension
        ub = self.upper_bounds if self.upper_bounds else (None,) * self.dimension
        if len(lb) != self.dimension or len(ub) != self.dimension:
            raise ValueError("lower_bounds and upper_bounds must match dimension")

        fixed_set = set(self.fixed_indices)
        for idx in fixed_set:
            if idx < 0 or idx >= self.dimension:
                raise ValueError(f"fixed index {idx} out of range [0, {self.dimension})")

        norm_lb: list[float | None] = []
        norm_ub: list[float | None] = []
        for i in range(self.dimension):
            lo, hi = lb[i], ub[i]
            if i in fixed_set:
                norm_lb.append(0.0)
                norm_ub.append(0.0)
                continue
            if lo is not None and hi is not None and lo > hi:
                raise ValueError(f"Invalid bounds at index {i}: {lo} > {hi}")
            if lo is not None and lo > 1e-12:
                raise ValueError(f"Admissible delta lower bound at {i} must be <= 0 (got {lo})")
            if hi is not None and hi < -1e-12:
                raise ValueError(f"Admissible delta upper bound at {i} must be >= 0 (got {hi})")
            norm_lb.append(lo)
            norm_ub.append(hi)

        object.__setattr__(self, "lower_bounds", tuple(norm_lb))
        object.__setattr__(self, "upper_bounds", tuple(norm_ub))
        object.__setattr__(self, "fixed_indices", tuple(sorted(fixed_set)))
        return self

    @classmethod
    def unconstrained(cls, dimension: int) -> "AdmissibleDomain":
        """Return unconstrained domain R^d."""
        return cls(dimension=dimension)

    def is_unconstrained(self) -> bool:
        """True if no finite box bounds and no fixed indices restrict D(x)."""
        return (
            not self.fixed_indices
            and all(lo is None for lo in self.lower_bounds)
            and all(hi is None for hi in self.upper_bounds)
        )

    def contains(self, delta: Sequence[float] | NDArray[np.float64], *, tol: float = 1e-8) -> bool:
        """Check whether delta lies inside D(x) within numerical tolerance."""
        if len(delta) != self.dimension:
            raise ValueError(f"Expected vector of length {self.dimension}")
        for i, val in enumerate(delta):
            v = float(val)
            lo = self.lower_bounds[i]
            hi = self.upper_bounds[i]
            if lo is not None and v < lo - tol:
                return False
            if hi is not None and v > hi + tol:
                return False
        return True

    def max_directional_increase(self, direction: Sequence[float] | NDArray[np.float64]) -> float:
        """Compute sup_{delta in D(x)} direction^T delta (returns +inf if unbounded above)."""
        if len(direction) != self.dimension:
            raise ValueError(f"Expected direction vector of length {self.dimension}")
        total = 0.0
        for i, coeff in enumerate(direction):
            c = float(coeff)
            if abs(c) <= 1e-15:
                continue
            if c > 0.0:
                hi = self.upper_bounds[i]
                if hi is None:
                    return math.inf
                total += c * hi
            else:
                lo = self.lower_bounds[i]
                if lo is None:
                    return math.inf
                total += c * lo
        return total

    def to_scipy_bounds(self) -> list[tuple[float | None, float | None]]:
        """Convert to (lb, ub) pairs compatible with scipy.optimize."""
        return [(self.lower_bounds[i], self.upper_bounds[i]) for i in range(self.dimension)]

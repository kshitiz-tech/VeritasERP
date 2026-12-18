"""Typed action models, constraint schemas, and epistemic robustness certificates."""

import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from enum import StrEnum

import numpy as np
from numpy.typing import NDArray
from pydantic import Field, model_validator

from backend.domain.common import CertificateType, VeritasModel
from backend.domain.decisions import RobustnessCertificate
from backend.robustness.metrics import NormType, PerturbationMetric


class FlipMechanism(StrEnum):
    """Exact mathematical cause of decision flip or invariance."""

    OPTIMALITY_FLIP = "OPTIMALITY_FLIP"
    NOMINAL_INFEASIBILITY = "NOMINAL_INFEASIBILITY"
    RIVAL_ACTIVATION = "RIVAL_ACTIVATION"
    EXACT_TIE = "EXACT_TIE"
    DEGENERATE_IDENTICAL_COST = "DEGENERATE_IDENTICAL_COST"
    UNREACHABLE_BOUNDARY = "UNREACHABLE_BOUNDARY"
    INFEASIBLE_BASE = "INFEASIBLE_BASE"
    REGRET_EXCEEDED = "REGRET_EXCEEDED"
    HEURISTIC_SENSITIVITY = "HEURISTIC_SENSITIVITY"


class LinearConstraint(VeritasModel):
    """Affine inequality constraint g(x) = coeffs^T x + offset <= 0."""

    label: str = Field(min_length=1, max_length=128)
    coeffs: tuple[float, ...] = Field(min_length=1)
    offset: float

    def evaluate(self, x: Sequence[float] | NDArray[np.float64]) -> float:
        """Evaluate g(x) = coeffs^T x + offset (feasible iff <= 0)."""
        vec = np.asarray(x, dtype=np.float64)
        w = np.asarray(self.coeffs, dtype=np.float64)
        if vec.shape != w.shape:
            raise ValueError(f"Expected vector length {len(self.coeffs)}, got {vec.shape}")
        return float(w @ vec + self.offset)

    def is_satisfied(self, x: Sequence[float] | NDArray[np.float64], *, tol: float = 1e-8) -> bool:
        """Return True when g(x) <= tol."""
        return self.evaluate(x) <= tol


class AffineActionModel(VeritasModel):
    """Affine action cost J(x) = weights^T x + bias with optional linear constraints."""

    action_id: str = Field(min_length=1, max_length=64)
    title: str = Field(default="", max_length=200)
    weights: tuple[float, ...] = Field(min_length=1)
    bias: float
    constraints: tuple[LinearConstraint, ...] = ()
    priority: int = 0

    @model_validator(mode="after")
    def validate_dimensions(self) -> "AffineActionModel":
        """Ensure all constraint coefficient vectors match weight dimension."""
        dim = len(self.weights)
        for con in self.constraints:
            if len(con.coeffs) != dim:
                raise ValueError(
                    f"Constraint '{con.label}' dimension ({len(con.coeffs)}) != weights ({dim})"
                )
        return self

    def evaluate_cost(self, x: Sequence[float] | NDArray[np.float64]) -> float:
        """Evaluate J(x) = weights^T x + bias."""
        vec = np.asarray(x, dtype=np.float64)
        w = np.asarray(self.weights, dtype=np.float64)
        if vec.shape != w.shape:
            raise ValueError(f"Expected vector length {len(self.weights)}, got {vec.shape}")
        return float(w @ vec + self.bias)

    def is_feasible(self, x: Sequence[float] | NDArray[np.float64], *, tol: float = 1e-8) -> bool:
        """Return True iff every linear constraint g_j(x) <= tol holds."""
        return all(con.is_satisfied(x, tol=tol) for con in self.constraints)

    def violated_constraints(
        self, x: Sequence[float] | NDArray[np.float64], *, tol: float = 1e-8
    ) -> tuple[str, ...]:
        """Return labels of constraints violated at x."""
        return tuple(con.label for con in self.constraints if not con.is_satisfied(x, tol=tol))


@dataclass(frozen=True)
class NonlinearActionModel:
    """General nonlinear or simulation-backed action model for Stage D evaluation."""

    action_id: str
    cost_fn: Callable[[NDArray[np.float64]], float]
    constraint_fns: tuple[tuple[str, Callable[[NDArray[np.float64]], float]], ...] = field(
        default_factory=tuple
    )
    lipschitz_constant: float | None = None
    priority: int = 0
    is_stochastic_simulation: bool = False

    def evaluate_cost(self, x: Sequence[float] | NDArray[np.float64]) -> float:
        """Evaluate J(x) deterministically at parameter vector x."""
        return float(self.cost_fn(np.asarray(x, dtype=np.float64)))

    def is_feasible(self, x: Sequence[float] | NDArray[np.float64], *, tol: float = 1e-8) -> bool:
        """Evaluate all g_j(x) <= tol."""
        vec = np.asarray(x, dtype=np.float64)
        return all(float(fn(vec)) <= tol for _, fn in self.constraint_fns)


class PairwiseFlipResult(VeritasModel):
    """Pairwise robustness boundary between nominal winner and one competing action/constraint."""

    rival_action_id: str
    mechanism: FlipMechanism
    radius: float = Field(ge=0.0)
    counterfactual_delta: tuple[float, ...] | None = None
    margin_at_nominal: float
    is_finite: bool = True
    notes: str = ""


class RobustnessAnalysisResult(VeritasModel):
    """Complete decision robustness verification result with strict epistemic tagging."""

    stage: str = Field(min_length=1, max_length=32)
    selected_action_id: str | None = None
    nominal_cost: float | None = None
    feasible_action_ids: tuple[str, ...] = ()
    infeasible_action_ids: tuple[str, ...] = ()
    tied_optimal_action_ids: tuple[str, ...] = ()
    certificate_type: CertificateType
    is_certified_lower_bound: bool
    norm_type: NormType
    radius: float = Field(ge=0.0)
    is_infinite_radius: bool = False
    epsilon_regret_threshold: float = Field(default=0.0, ge=0.0)
    flip_mechanism: FlipMechanism
    closest_rival_action_id: str | None = None
    violated_constraint_label: str | None = None
    counterfactual_delta: tuple[float, ...] | None = None
    counterfactual_state: tuple[float, ...] | None = None
    dominant_parameter: str | None = None
    parameter_contributions: dict[str, float] = Field(default_factory=dict)
    chi2_coverage_probability: float | None = Field(default=None, ge=0.0, le=1.0)
    chebyshev_coverage_lower_bound: float | None = Field(default=None, ge=0.0, le=1.0)
    pairwise_results: tuple[PairwiseFlipResult, ...] = ()
    scaling_description: str = Field(min_length=1, max_length=256)
    counterfactual_summary: str = Field(min_length=1, max_length=512)
    is_nonlinear_or_simulation: bool = False
    has_global_proof: bool = True

    @model_validator(mode="after")
    def enforce_epistemic_honesty(self) -> "RobustnessAnalysisResult":
        """Enforce AGENTS.md 1.3 and R4: forbid claiming EXACT or lower bound without proof."""
        if (
            self.certificate_type == CertificateType.HEURISTIC_ESTIMATE
            and self.is_certified_lower_bound
        ):
            raise ValueError("HEURISTIC_ESTIMATE cannot set is_certified_lower_bound=True")
        if (
            self.certificate_type == CertificateType.FEASIBLE_UPPER_BOUND
            and self.is_certified_lower_bound
        ):
            raise ValueError("FEASIBLE_UPPER_BOUND cannot set is_certified_lower_bound=True")
        if (
            self.is_nonlinear_or_simulation
            and self.certificate_type == CertificateType.EXACT
            and not self.has_global_proof
        ):
            raise ValueError("Nonlinear/simulation models cannot emit EXACT without a global proof")
        return self

    def to_domain_certificate(
        self,
        *,
        certificate_id: str,
        decision_id: str,
        metric: PerturbationMetric,
        epsilon_result: "RobustnessAnalysisResult | None" = None,
    ) -> RobustnessCertificate:
        """Convert analysis output into the canonical domain RobustnessCertificate schema."""
        finite_radius = self.radius if math.isfinite(self.radius) else 1e12
        eps_threshold = (
            epsilon_result.epsilon_regret_threshold
            if epsilon_result is not None
            else (self.epsilon_regret_threshold if self.epsilon_regret_threshold > 0.0 else None)
        )
        eps_radius = (
            (epsilon_result.radius if math.isfinite(epsilon_result.radius) else 1e12)
            if epsilon_result is not None
            else (finite_radius if self.epsilon_regret_threshold > 0.0 else None)
        )
        units_desc = ", ".join(f"{k}[{v}]" for k, v in metric.units_map.items())
        return RobustnessCertificate(
            id=certificate_id,
            decision_id=decision_id,
            certificate_type=self.certificate_type,
            norm_type=self.norm_type.value,
            scaling_description=f"{self.scaling_description} ({units_desc})"[:256],
            radius_value=round(finite_radius, 8),
            epsilon_regret_threshold=eps_threshold,
            epsilon_radius_value=round(eps_radius, 8) if eps_radius is not None else None,
            closest_rival_action_id=self.closest_rival_action_id,
            dominant_parameter=self.dominant_parameter,
            counterfactual_summary=self.counterfactual_summary[:512],
            is_certified_lower_bound=self.is_certified_lower_bound,
        )

"""Stage F selective verification policy and Value-of-Information (VOI) ranking."""

import math

from pydantic import Field

from backend.domain.common import CertificateType, OperatingMode, VeritasModel
from backend.domain.decisions import VerificationVerdict
from backend.robustness.bounds import RegretMetrics
from backend.robustness.models import FlipMechanism, RobustnessAnalysisResult


class SelectivePolicyThresholds(VeritasModel):
    """Calibrated thresholds governing Stage F selective verification verdicts."""

    c_min: float = Field(default=0.75, ge=0.0, le=1.0)
    tau_info: float = Field(default=1.0, ge=0.0)
    tau_safe: float = Field(default=1.5, ge=0.0)
    theta_dom: float = Field(default=0.40, gt=0.0, le=1.0)
    r_safe: float = Field(default=1500.0, ge=0.0)
    r_abort: float = Field(default=10000.0, ge=0.0)
    b_auto: float = Field(default=25000.0, ge=0.0)


class StateCompletenessReport(VeritasModel):
    """Observability, staleness, and operational exposure context for Stage F gating."""

    completeness_score: float = Field(default=1.0, ge=0.0, le=1.0)
    imputed_parameters: tuple[str, ...] = ()
    uncertain_parameters: tuple[str, ...] = ()
    non_recoverable_critical_fields: tuple[str, ...] = ()
    is_stale: bool = False
    solver_suboptimal: bool = False
    rbac_authorized: bool = True
    financial_exposure: float = Field(default=0.0, ge=0.0)
    involves_consequential_write: bool = False
    involves_supplier_switch_or_sla_breach: bool = False


class ValueOfInformationItem(VeritasModel):
    """Ranked parameter whose verification yields the largest robustness margin gain."""

    parameter_name: str
    attribution_share: float = Field(ge=0.0, le=1.0)
    abs_delta_at_boundary: float = Field(ge=0.0)
    is_imputed_or_uncertain: bool


class SelectivePolicyDecision(VeritasModel):
    """Output of Stage F selective verification policy with traceable reasons."""

    verdict: VerificationVerdict
    effective_radius: float = Field(ge=0.0)
    certificate_type: CertificateType
    is_certified_lower_bound: bool
    voi_ranking: tuple[ValueOfInformationItem, ...] = ()
    reasons: tuple[str, ...] = ()


def rank_value_of_information(
    robustness: RobustnessAnalysisResult,
    parameter_names: tuple[str, ...],
    state_report: StateCompletenessReport,
) -> tuple[ValueOfInformationItem, ...]:
    """Rank parameters by directional boundary weight and uncertain/imputed status."""
    uncertain_set = set(state_report.imputed_parameters) | set(state_report.uncertain_parameters)
    items: list[ValueOfInformationItem] = []
    delta = robustness.counterfactual_delta
    for idx, name in enumerate(parameter_names):
        share = float(robustness.parameter_contributions.get(name, 0.0))
        abs_d = abs(float(delta[idx])) if delta is not None and idx < len(delta) else 0.0
        items.append(
            ValueOfInformationItem(
                parameter_name=name,
                attribution_share=round(share, 6),
                abs_delta_at_boundary=round(abs_d, 6),
                is_imputed_or_uncertain=(name in uncertain_set),
            )
        )
    items.sort(
        key=lambda it: (
            -int(it.is_imputed_or_uncertain),
            -it.attribution_share,
            it.parameter_name,
        )
    )
    return tuple(items)


def evaluate_selective_policy(
    robustness: RobustnessAnalysisResult,
    *,
    parameter_names: tuple[str, ...],
    state_report: StateCompletenessReport,
    regret: RegretMetrics | None = None,
    thresholds: SelectivePolicyThresholds | None = None,
    operating_mode: OperatingMode = OperatingMode.SYNTHETIC_TWIN,
) -> SelectivePolicyDecision:
    """Evaluate Stage F verdict: RECALCULATE, ABSTAIN, REQUEST_INFO, ESCALATE, or PROCEED."""
    cfg = thresholds if thresholds is not None else SelectivePolicyThresholds()
    reasons: list[str] = []

    # Use certified/exact radius if certified; degrade effective radius to 0.0 if heuristic-only
    # when checking safety threshold, while keeping raw radius visible.
    raw_radius = robustness.radius
    effective_radius = raw_radius if robustness.is_certified_lower_bound else 0.0
    voi = rank_value_of_information(robustness, parameter_names, state_report)

    # 1. RECALCULATE: suboptimal/timed-out solver or stale state snapshot
    if state_report.solver_suboptimal or state_report.is_stale:
        if state_report.solver_suboptimal:
            reasons.append("Optimization solver terminated suboptimally or hit time limit.")
        if state_report.is_stale:
            reasons.append("Observable ERP state snapshot is stale beyond freshness TTL.")
        return SelectivePolicyDecision(
            verdict=VerificationVerdict.RECALCULATE,
            effective_radius=effective_radius,
            certificate_type=robustness.certificate_type,
            is_certified_lower_bound=robustness.is_certified_lower_bound,
            voi_ranking=voi,
            reasons=tuple(reasons),
        )

    # 2. ABSTAIN: no feasible actions, unrecoverable low completeness, or excessive tail regret
    if (
        robustness.selected_action_id is None
        or robustness.flip_mechanism == FlipMechanism.INFEASIBLE_BASE
    ):
        reasons.append("No feasible mitigation action exists under current constraints.")
    if state_report.completeness_score < cfg.c_min and state_report.non_recoverable_critical_fields:
        reasons.append(
            f"State completeness {state_report.completeness_score:.2f} < {cfg.c_min:.2f} "
            f"with non-recoverable critical fields: "
            f"{', '.join(state_report.non_recoverable_critical_fields)}."
        )
    if regret is not None and regret.cvar_95_regret > cfg.r_abort:
        reasons.append(
            f"Tail regret CVaR_0.95={regret.cvar_95_regret:.2f} exceeds abort limit "
            f"{cfg.r_abort:.2f}."
        )
    if not state_report.rbac_authorized:
        reasons.append("Actor lacks RBAC authorization for this decision scope.")

    if reasons:
        return SelectivePolicyDecision(
            verdict=VerificationVerdict.ABSTAIN,
            effective_radius=effective_radius,
            certificate_type=robustness.certificate_type,
            is_certified_lower_bound=robustness.is_certified_lower_bound,
            voi_ranking=voi,
            reasons=tuple(reasons),
        )

    # 3. REQUEST_INFORMATION: low radius dominated by uncertain/imputed fields (or low completeness)
    uncertain_items = [it for it in voi if it.is_imputed_or_uncertain]
    uncertain_share = sum(it.attribution_share for it in uncertain_items)
    max_uncertain_single = max((it.attribution_share for it in uncertain_items), default=0.0)
    if state_report.completeness_score < cfg.c_min and uncertain_items:
        reasons.append(
            f"State completeness {state_report.completeness_score:.2f} < {cfg.c_min:.2f}; "
            f"verifying {uncertain_items[0].parameter_name} can restore state fidelity."
        )
    elif (
        math.isfinite(raw_radius)
        and raw_radius < cfg.tau_info
        and (max_uncertain_single > cfg.theta_dom or uncertain_share > cfg.theta_dom)
    ):
        top_field = uncertain_items[0].parameter_name if uncertain_items else "unknown"
        reasons.append(
            f"Robustness radius {raw_radius:.4f} < tau_info={cfg.tau_info:.2f} and "
            f"uncertain/imputed parameters account for {uncertain_share:.1%} "
            f"(> {cfg.theta_dom:.1%}); verify '{top_field}' first."
        )

    if reasons:
        return SelectivePolicyDecision(
            verdict=VerificationVerdict.REQUEST_INFORMATION,
            effective_radius=effective_radius,
            certificate_type=robustness.certificate_type,
            is_certified_lower_bound=robustness.is_certified_lower_bound,
            voi_ranking=voi,
            reasons=tuple(reasons),
        )

    # 4. ESCALATE_HUMAN: high exposure, uncertified heuristic, small radius, or tail regret > r_safe
    if not robustness.is_certified_lower_bound:
        reasons.append(
            f"Certificate type is {robustness.certificate_type.value} "
            "(not a certified lower bound)."
        )
    if effective_radius < cfg.tau_safe:
        reasons.append(
            f"Certified effective radius {effective_radius:.4f} < tau_safe={cfg.tau_safe:.2f}."
        )
    if state_report.involves_consequential_write:
        reasons.append("Action triggers consequential ERP write requiring human review.")
    if state_report.financial_exposure > cfg.b_auto:
        reasons.append(
            f"Financial exposure ${state_report.financial_exposure:,.2f} exceeds "
            f"auto-threshold ${cfg.b_auto:,.2f}."
        )
    if state_report.involves_supplier_switch_or_sla_breach:
        reasons.append("Action involves supplier switch or SLA deadline risk.")
    if regret is not None and regret.cvar_95_regret > cfg.r_safe:
        reasons.append(
            f"Tail regret CVaR_0.95={regret.cvar_95_regret:.2f} > safe limit {cfg.r_safe:.2f}."
        )

    if reasons:
        return SelectivePolicyDecision(
            verdict=VerificationVerdict.ESCALATE_HUMAN,
            effective_radius=effective_radius,
            certificate_type=robustness.certificate_type,
            is_certified_lower_bound=robustness.is_certified_lower_bound,
            voi_ranking=voi,
            reasons=tuple(reasons),
        )

    # 5. PROCEED: certified radius >= tau_safe, high completeness, bounded regret
    verdict = (
        VerificationVerdict.PROCEED_WITH_APPROVAL
        if operating_mode == OperatingMode.SAP_LIVE
        else VerificationVerdict.PROCEED_LOW_RISK
    )
    return SelectivePolicyDecision(
        verdict=verdict,
        effective_radius=effective_radius,
        certificate_type=robustness.certificate_type,
        is_certified_lower_bound=robustness.is_certified_lower_bound,
        voi_ranking=voi,
        reasons=(
            f"Certified radius {effective_radius:.4f} >= tau_safe={cfg.tau_safe:.2f}, "
            f"completeness={state_report.completeness_score:.2f} >= {cfg.c_min:.2f}, "
            "and tail regret within safe tolerance.",
        ),
    )

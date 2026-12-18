"""Unit tests for Decision Robustness Core (Stages A-F, unit invariance, and epistemic tags)."""

import math

import numpy as np
import pytest
from backend.domain.common import CertificateType, OperatingMode
from backend.domain.decisions import FeasibilityStatus, VerificationVerdict
from backend.optimization import (
    ProcurementProblemInstance,
    SupplierQuote,
    generate_candidate_actions,
)
from backend.robustness import (
    AdmissibleDomain,
    AffineActionModel,
    FlipMechanism,
    HingeTerm,
    LinearConstraint,
    NonlinearActionModel,
    NormType,
    PerturbationMetric,
    PiecewiseAffineActionModel,
    RobustnessAnalysisResult,
    SelectivePolicyThresholds,
    StateCompletenessReport,
    build_procurement_nonlinear_models,
    build_procurement_pwa_models,
    compute_lipschitz_lower_bound,
    compute_local_heuristic_radius,
    compute_regret_metrics,
    default_procurement_metric,
    evaluate_selective_policy,
    search_feasible_upper_bound,
    solve_pwa_hinge_exact,
    solve_stage_a_pairwise,
    solve_stage_b_multi_action,
    solve_stage_c_constrained,
    verify_nonlinear_robustness,
)
from scipy.optimize import minimize


def _procurement_metric(norm_type: NormType = NormType.L2) -> PerturbationMetric:
    # x = [supplier_delay_days, backup_price_usd, demand_units]
    if norm_type == NormType.MAHALANOBIS:
        cov = (
            (4.0, 3.0, 0.0),
            (3.0, 25.0, 0.0),
            (0.0, 0.0, 400.0),
        )
        return PerturbationMetric(
            parameter_names=("supplier_delay", "backup_price", "demand"),
            units_map={"supplier_delay": "days", "backup_price": "USD/unit", "demand": "units"},
            norm_type=NormType.MAHALANOBIS,
            covariance_matrix=cov,
        )
    return PerturbationMetric(
        parameter_names=("supplier_delay", "backup_price", "demand"),
        units_map={"supplier_delay": "days", "backup_price": "USD/unit", "demand": "units"},
        norm_type=norm_type,
        scales=(2.0, 5.0, 20.0),
    )


@pytest.mark.unit
def test_metric_validation_and_unit_conversion_invariance() -> None:
    # Missing unit rejected
    with pytest.raises(ValueError, match="units_map"):
        PerturbationMetric(
            parameter_names=("delay", "price"),
            units_map={"delay": "days"},
            scales=(1.0, 2.0),
        )
    # Non-SPD covariance rejected
    with pytest.raises(ValueError, match="positive definite"):
        PerturbationMetric(
            parameter_names=("a", "b"),
            units_map={"a": "days", "b": "USD"},
            norm_type=NormType.MAHALANOBIS,
            covariance_matrix=((1.0, 2.0), (2.0, 1.0)),
        )

    # Unit invariance: converting supplier_delay from days -> hours (x24) leaves r*(x) invariant
    for norm_type in (NormType.L1, NormType.L2, NormType.LINF, NormType.MAHALANOBIS):
        metric_days = _procurement_metric(norm_type)
        x_days = np.array([10.0, 60.0, 100.0], dtype=np.float64)
        a1_days = AffineActionModel(
            action_id="WAIT",
            weights=(1200.0, 0.0, 50.0),
            bias=-4000.0,
            constraints=(
                LinearConstraint(
                    label="HARD_SLA",
                    coeffs=(1.0, 0.0, 0.02),
                    offset=-14.0,  # delay + 0.02*demand <= 14
                ),
            ),
        )
        a2_days = AffineActionModel(
            action_id="SWITCH",
            weights=(0.0, 100.0, 62.0),
            bias=-2000.0,
        )
        dom_days = AdmissibleDomain(
            dimension=3,
            lower_bounds=(-5.0, -20.0, -30.0),
            upper_bounds=(10.0, 40.0, 50.0),
        )
        res_days = solve_stage_c_constrained(
            [a1_days, a2_days], x_days, metric_days, domain=dom_days
        )

        # Convert delay to hours (factor = 24.0)
        factor = 24.0
        metric_hrs = metric_days.rescale_parameter(
            "supplier_delay", factor=factor, new_unit="hours"
        )
        x_hrs = np.array([10.0 * factor, 60.0, 100.0], dtype=np.float64)
        a1_hrs = AffineActionModel(
            action_id="WAIT",
            weights=(1200.0 / factor, 0.0, 50.0),
            bias=-4000.0,
            constraints=(
                LinearConstraint(
                    label="HARD_SLA",
                    coeffs=(1.0 / factor, 0.0, 0.02),
                    offset=-14.0,
                ),
            ),
        )
        a2_hrs = AffineActionModel(
            action_id="SWITCH",
            weights=(0.0, 100.0, 62.0),
            bias=-2000.0,
        )
        dom_hrs = AdmissibleDomain(
            dimension=3,
            lower_bounds=(-5.0 * factor, -20.0, -30.0),
            upper_bounds=(10.0 * factor, 40.0, 50.0),
        )
        res_hrs = solve_stage_c_constrained([a1_hrs, a2_hrs], x_hrs, metric_hrs, domain=dom_hrs)

        assert res_hrs.radius == pytest.approx(res_days.radius, abs=1e-7)
        assert res_hrs.flip_mechanism == res_days.flip_mechanism
        assert res_hrs.dominant_parameter == res_days.dominant_parameter


@pytest.mark.unit
@pytest.mark.parametrize(
    "norm_type", [NormType.L1, NormType.L2, NormType.LINF, NormType.MAHALANOBIS]
)
def test_stage_a_analytical_matches_numerical_optimization_across_norms(
    norm_type: NormType,
) -> None:
    metric = _procurement_metric(norm_type)
    x = np.array([8.0, 60.0, 100.0], dtype=np.float64)
    a_best = AffineActionModel(action_id="A1", weights=(1000.0, 0.0, 50.0), bias=-1000.0)
    a_rival = AffineActionModel(action_id="A2", weights=(100.0, 80.0, 55.0), bias=2500.0)

    res = solve_stage_a_pairwise(a_best, a_rival, x, metric)
    assert res.is_finite
    assert res.counterfactual_delta is not None
    delta = np.asarray(res.counterfactual_delta, dtype=np.float64)
    assert metric.norm(delta) == pytest.approx(res.radius, abs=1e-8)
    assert a_rival.evaluate_cost(x + delta) == pytest.approx(
        a_best.evaluate_cost(x + delta), abs=1e-6
    )

    # Independent SciPy numerical check: min ||delta|| s.t. J_best(x+d) - J_rival(x+d) >= 0
    def num_obj(d: np.ndarray) -> float:
        return metric.norm(d)

    con = {
        "type": "ineq",
        "fun": lambda d: a_best.evaluate_cost(x + d) - a_rival.evaluate_cost(x + d),
    }
    num_res = minimize(
        num_obj,
        np.ones(3, dtype=np.float64) * 0.5,
        constraints=[con],
        method="SLSQP",
        options={"ftol": 1e-12, "maxiter": 500},
    )
    assert num_res.success
    assert res.radius == pytest.approx(float(num_res.fun), abs=1e-5)


@pytest.mark.unit
def test_stage_a_and_b_degenerate_cases_and_box_clipping() -> None:
    metric = _procurement_metric(NormType.L2)
    x = np.array([5.0, 50.0, 100.0], dtype=np.float64)

    # 1. Exact tie with non-zero gradient -> radius = 0.0, EXACT_TIE
    t1 = AffineActionModel(action_id="T1", weights=(100.0, 10.0, 1.0), bias=0.0)
    t2 = AffineActionModel(action_id="T2", weights=(50.0, 20.0, 1.0), bias=-250.0)
    assert t1.evaluate_cost(x) == pytest.approx(t2.evaluate_cost(x))
    tie_res = solve_stage_a_pairwise(t1, t2, x, metric)
    assert tie_res.radius == 0.0
    assert tie_res.mechanism == FlipMechanism.EXACT_TIE

    # With epsilon > 0 on a tie, radius becomes strictly positive!
    tie_eps = solve_stage_a_pairwise(t1, t2, x, metric, epsilon=100.0)
    assert tie_eps.radius > 0.0

    # 2. Parallel costs -> inf, UNREACHABLE_BOUNDARY
    p1 = AffineActionModel(action_id="P1", weights=(100.0, 10.0, 1.0), bias=0.0)
    p2 = AffineActionModel(action_id="P2", weights=(100.0, 10.0, 1.0), bias=500.0)
    par_res = solve_stage_a_pairwise(p1, p2, x, metric)
    assert not par_res.is_finite
    assert math.isinf(par_res.radius)
    assert par_res.mechanism == FlipMechanism.UNREACHABLE_BOUNDARY

    # 3. Identical costs -> inf, DEGENERATE_IDENTICAL_COST
    id_res = solve_stage_a_pairwise(p1, p1.model_copy(update={"action_id": "P1_COPY"}), x, metric)
    assert not id_res.is_finite
    assert id_res.mechanism == FlipMechanism.DEGENERATE_IDENTICAL_COST

    # 4. Restricted box domain making flip unreachable
    small_box = AdmissibleDomain(
        dimension=3,
        lower_bounds=(-0.1, -0.1, -0.1),
        upper_bounds=(0.1, 0.1, 0.1),
    )
    a1 = AffineActionModel(action_id="A1", weights=(100.0, 0.0, 0.0), bias=0.0)
    a2 = AffineActionModel(action_id="A2", weights=(0.0, 0.0, 0.0), bias=1000.0)
    unreach = solve_stage_a_pairwise(a1, a2, x, metric, domain=small_box)
    assert not unreach.is_finite
    assert unreach.mechanism == FlipMechanism.UNREACHABLE_BOUNDARY

    # 5. Box-clipped exact analytical step + fixed index with correlated Mahalanobis
    m_cov = _procurement_metric(NormType.MAHALANOBIS)
    dom_fixed = AdmissibleDomain(
        dimension=3,
        lower_bounds=(-10.0, 0.0, -50.0),
        upper_bounds=(1.0, 0.0, 50.0),  # backup_price fixed, delay capped at +1.0
        fixed_indices=(1,),
    )
    # Needs 100*d_delay + 50*d_demand >= 300; delay capped at 1.0 -> demand must cover remaining 200
    a_x = AffineActionModel(action_id="AX", weights=(100.0, 20.0, 50.0), bias=0.0)
    a_y = AffineActionModel(action_id="AY", weights=(0.0, 20.0, 0.0), bias=5800.0)
    box_res = solve_stage_b_multi_action([a_x, a_y], x, m_cov, domain=dom_fixed)
    assert not box_res.is_infinite_radius
    assert box_res.counterfactual_delta is not None
    assert box_res.counterfactual_delta[1] == pytest.approx(0.0, abs=1e-10)
    assert box_res.counterfactual_delta[0] <= 1.0 + 1e-7
    assert a_y.evaluate_cost(x + np.asarray(box_res.counterfactual_delta)) == pytest.approx(
        a_x.evaluate_cost(x + np.asarray(box_res.counterfactual_delta)), abs=1e-5
    )


@pytest.mark.unit
def test_stage_c_constrained_optimality_infeasibility_cliff_and_rival_activation() -> None:
    metric = _procurement_metric(NormType.L2)
    x = np.array([10.0, 60.0, 100.0], dtype=np.float64)

    # Case 1: Feasibility cliff triggers before optimality flip
    winner = AffineActionModel(
        action_id="EXPEDITE",
        weights=(200.0, 0.0, 20.0),
        bias=1000.0,
        constraints=(
            LinearConstraint(
                label="HARD_SLA_12D",
                coeffs=(1.0, 0.0, 0.0),
                offset=-11.0,  # delay <= 11 => delta_delay <= 1.0 => radius = 1.0 / 2.0 = 0.5
            ),
        ),
    )
    rival = AffineActionModel(
        action_id="SWITCH",
        weights=(0.0, 100.0, 30.0),
        bias=3000.0,  # nominal cost 9000 vs winner 5000 (margin 4000 >> cliff)
    )
    res_cliff = solve_stage_c_constrained([winner, rival], x, metric)
    assert res_cliff.selected_action_id == "EXPEDITE"
    assert res_cliff.flip_mechanism == FlipMechanism.NOMINAL_INFEASIBILITY
    assert res_cliff.violated_constraint_label == "HARD_SLA_12D"
    assert res_cliff.radius == pytest.approx(0.5, abs=1e-6)

    # Case 2: Boundary cliff g(x) == 0 -> radius == 0.0
    x_on_cliff = np.array([11.0, 60.0, 100.0], dtype=np.float64)
    res_zero_cliff = solve_stage_c_constrained([winner, rival], x_on_cliff, metric)
    assert res_zero_cliff.flip_mechanism == FlipMechanism.NOMINAL_INFEASIBILITY
    assert res_zero_cliff.radius == pytest.approx(0.0, abs=1e-8)

    # Case 3: Nominally infeasible cheaper rival activates when constraint relaxes
    expensive_feas = AffineActionModel(
        action_id="BACKUP_EXPENSIVE",
        weights=(0.0, 0.0, 0.0),
        bias=10000.0,
    )
    cheaper_blocked = AffineActionModel(
        action_id="DIRECT_CHEAP",
        weights=(0.0, 0.0, 0.0),
        bias=4000.0,
        constraints=(
            LinearConstraint(
                label="MOQ_DEMAND_FLOOR",
                coeffs=(0.0, 0.0, -1.0),
                offset=130.0,  # requires demand >= 130 (at x[2]=100, needs +30 => r = 30/20 = 1.5)
            ),
        ),
    )
    res_act = solve_stage_c_constrained([expensive_feas, cheaper_blocked], x, metric)
    assert res_act.selected_action_id == "BACKUP_EXPENSIVE"
    assert res_act.infeasible_action_ids == ("DIRECT_CHEAP",)
    assert res_act.flip_mechanism == FlipMechanism.RIVAL_ACTIVATION
    assert res_act.closest_rival_action_id == "DIRECT_CHEAP"
    assert res_act.radius == pytest.approx(1.5, abs=1e-6)

    # Case 4: All actions infeasible at nominal -> INFEASIBLE_BASE
    res_none = solve_stage_c_constrained([cheaper_blocked], x, metric)
    assert res_none.selected_action_id is None
    assert res_none.flip_mechanism == FlipMechanism.INFEASIBLE_BASE


@pytest.mark.unit
def test_stage_d_epistemic_honesty_bounds_and_pwa_hinge_exactness() -> None:
    metric = PerturbationMetric(
        parameter_names=("z1", "z2"),
        units_map={"z1": "u", "z2": "u"},
        norm_type=NormType.L2,
        scales=(1.0, 1.0),
    )
    # Epistemic dishonesty must fail Pydantic validation
    with pytest.raises(ValueError, match="HEURISTIC_ESTIMATE"):
        RobustnessAnalysisResult(
            stage="BAD",
            certificate_type=CertificateType.HEURISTIC_ESTIMATE,
            is_certified_lower_bound=True,
            norm_type=NormType.L2,
            radius=1.0,
            flip_mechanism=FlipMechanism.HEURISTIC_SENSITIVITY,
            scaling_description="unit",
            counterfactual_summary="invalid",
        )
    with pytest.raises(ValueError, match="global proof"):
        RobustnessAnalysisResult(
            stage="BAD_EXACT",
            certificate_type=CertificateType.EXACT,
            is_certified_lower_bound=True,
            norm_type=NormType.L2,
            radius=1.0,
            flip_mechanism=FlipMechanism.OPTIMALITY_FLIP,
            scaling_description="unit",
            counterfactual_summary="invalid",
            is_nonlinear_or_simulation=True,
            has_global_proof=False,
        )

    # Smooth nonlinear test where exact flip is on circle ||x + delta||_2 == 2.0 at x=(0,0):
    # a_best(v) = ||v||_2^2, a_rival(v) = 4.0 -> flip at exact r* = 2.0!
    # Inside ||delta|| <= 3.0, ||v||^2 has Lipschitz constant <= 6.0.
    x = np.array([0.0, 0.0], dtype=np.float64)
    a_nl_1 = NonlinearActionModel(
        action_id="NL_QUAD",
        cost_fn=lambda v: float(v @ v),
        lipschitz_constant=6.0,
    )
    a_nl_2 = NonlinearActionModel(
        action_id="NL_CONST",
        cost_fn=lambda _v: 4.0,
        lipschitz_constant=0.0,
    )
    bundle = verify_nonlinear_robustness([a_nl_1, a_nl_2], x, metric, seed=42)
    assert bundle.certified_lower_bound is not None
    assert bundle.certified_lower_bound.certificate_type == CertificateType.CERTIFIED_LOWER_BOUND
    assert bundle.certified_lower_bound.is_certified_lower_bound is True
    assert bundle.feasible_upper_bound is not None
    assert bundle.feasible_upper_bound.certificate_type == CertificateType.FEASIBLE_UPPER_BOUND
    assert bundle.feasible_upper_bound.is_certified_lower_bound is False
    assert bundle.heuristic_estimate.certificate_type == CertificateType.HEURISTIC_ESTIMATE
    assert bundle.heuristic_estimate.is_certified_lower_bound is False

    # Fundamental certification inequality: r_LB <= r_true (2.0) <= r_UB
    assert bundle.certified_lower_bound.radius <= 2.0 + 1e-8
    assert bundle.feasible_upper_bound.radius >= 2.0 - 1e-6
    assert bundle.feasible_upper_bound.radius < 2.1

    # Missing Lipschitz constant refuses to fabricate certified LB
    no_lip = NonlinearActionModel(action_id="NO_LIP", cost_fn=lambda v: float(v @ v))
    assert compute_lipschitz_lower_bound([no_lip, a_nl_2], x, metric) is None
    assert compute_local_heuristic_radius([no_lip, a_nl_2], x, metric).certificate_type == (
        CertificateType.HEURISTIC_ESTIMATE
    )
    assert search_feasible_upper_bound([a_nl_1, a_nl_2], x, metric, seed=42) is not None

    # Exact PWA hinge model: lateness penalty 1000 * max(0, delay - 8.0)
    # Nominal delay = 6.0 (0 lateness): Wait costs 2000; Switch costs 4000.
    # For delay <= 8.0, Wait=2000; above 8.0, Wait = 2000 + 1000*(delay - 8.0).
    # Exact flip to Switch occurs at delay = 10.0 => delta_delay = +4.0 => r* = 4.0!
    # Notice: local linearization at delay=6 has zero slope (would wrongly say r=inf!),
    # whereas exact PWA regime enumeration finds r* = 4.0!
    pwa_wait = PiecewiseAffineActionModel(
        action_id="WAIT_PWA",
        weights=(0.0, 0.0),
        bias=2000.0,
        hinges=(
            HingeTerm(label="LATE_PENALTY", multiplier=1000.0, coeffs=(1.0, 0.0), offset=-8.0),
        ),
    )
    pwa_switch = PiecewiseAffineActionModel(
        action_id="SWITCH_PWA",
        weights=(0.0, 0.0),
        bias=4000.0,
    )
    pwa_res = solve_pwa_hinge_exact([pwa_wait, pwa_switch], np.array([6.0, 0.0]), metric)
    assert pwa_res.certificate_type == CertificateType.EXACT
    assert pwa_res.radius == pytest.approx(4.0, abs=1e-6)


@pytest.mark.unit
def test_stage_e_epsilon_regret_monotonicity_and_cvar() -> None:
    metric = _procurement_metric(NormType.L2)
    x = np.array([8.0, 60.0, 100.0], dtype=np.float64)
    a1 = AffineActionModel(action_id="A1", weights=(1000.0, 0.0, 0.0), bias=0.0)
    a2 = AffineActionModel(action_id="A2", weights=(0.0, 0.0, 0.0), bias=10000.0)

    r0 = solve_stage_c_constrained([a1, a2], x, metric, epsilon=0.0).radius
    r1 = solve_stage_c_constrained([a1, a2], x, metric, epsilon=500.0).radius
    r2 = solve_stage_c_constrained([a1, a2], x, metric, epsilon=2000.0).radius
    assert r0 < r1 < r2
    assert r0 == pytest.approx(1.0, abs=1e-6)  # +2 days / scale 2.0 = 1.0
    assert r1 == pytest.approx(1.25, abs=1e-6)  # +2.5 days / 2.0 = 1.25

    reg_a = compute_regret_metrics([a1, a2], x, metric, epsilon=500.0, num_samples=400, seed=123)
    reg_b = compute_regret_metrics([a1, a2], x, metric, epsilon=500.0, num_samples=400, seed=123)
    assert reg_a == reg_b
    assert reg_a.cvar_95_regret >= reg_a.expected_regret >= 0.0


@pytest.mark.unit
def test_stage_f_selective_verification_verdicts_and_voi() -> None:
    metric = _procurement_metric(NormType.L2)
    x = np.array([9.0, 60.0, 100.0], dtype=np.float64)
    a1 = AffineActionModel(action_id="EXPEDITE", weights=(1000.0, 0.0, 0.0), bias=0.0)
    a2 = AffineActionModel(action_id="SWITCH", weights=(0.0, 0.0, 0.0), bias=10000.0)
    # Margin = 1000 -> delta_delay = +1.0 -> radius = 0.5 (below tau_info=1.0), 100% supplier_delay
    rob_low = solve_stage_c_constrained([a1, a2], x, metric)
    thresholds = SelectivePolicyThresholds(
        c_min=0.8, tau_info=1.0, tau_safe=1.5, theta_dom=0.4, r_safe=1500.0, r_abort=10000.0
    )

    # 1. RECALCULATE on stale snapshot
    dec_recalc = evaluate_selective_policy(
        rob_low,
        parameter_names=metric.parameter_names,
        state_report=StateCompletenessReport(is_stale=True),
        thresholds=thresholds,
    )
    assert dec_recalc.verdict == VerificationVerdict.RECALCULATE

    # 2. REQUEST_INFORMATION when radius < tau_info and dominant parameter is imputed
    dec_info = evaluate_selective_policy(
        rob_low,
        parameter_names=metric.parameter_names,
        state_report=StateCompletenessReport(
            completeness_score=0.9,
            imputed_parameters=("supplier_delay",),
        ),
        thresholds=thresholds,
    )
    assert dec_info.verdict == VerificationVerdict.REQUEST_INFORMATION
    assert dec_info.voi_ranking[0].parameter_name == "supplier_delay"

    # 3. ESCALATE_HUMAN when parameters are verified (not imputed) but radius < tau_safe
    dec_esc = evaluate_selective_policy(
        rob_low,
        parameter_names=metric.parameter_names,
        state_report=StateCompletenessReport(completeness_score=0.95),
        thresholds=thresholds,
    )
    assert dec_esc.verdict == VerificationVerdict.ESCALATE_HUMAN

    # 4. ABSTAIN when no feasible action exists
    rob_infeas = solve_stage_c_constrained(
        [
            AffineActionModel(
                action_id="BLOCKED",
                weights=(1.0, 0.0, 0.0),
                bias=0.0,
                constraints=(
                    LinearConstraint(label="IMPOSSIBLE", coeffs=(0.0, 0.0, 0.0), offset=1.0),
                ),
            )
        ],
        x,
        metric,
    )
    dec_abs = evaluate_selective_policy(
        rob_infeas,
        parameter_names=metric.parameter_names,
        state_report=StateCompletenessReport(completeness_score=1.0),
        thresholds=thresholds,
    )
    assert dec_abs.verdict == VerificationVerdict.ABSTAIN

    # 5. PROCEED_LOW_RISK (simulation) vs PROCEED_WITH_APPROVAL (SAP_LIVE) when safe
    x_safe = np.array([2.0, 60.0, 100.0], dtype=np.float64)
    rob_safe = solve_stage_c_constrained([a1, a2], x_safe, metric)  # radius = 8/2 = 4.0 >= 1.5
    reg_safe = compute_regret_metrics([a1, a2], x_safe, metric, num_samples=200, seed=42)

    dec_sim = evaluate_selective_policy(
        rob_safe,
        parameter_names=metric.parameter_names,
        state_report=StateCompletenessReport(completeness_score=0.98, financial_exposure=2000.0),
        regret=reg_safe,
        thresholds=thresholds,
        operating_mode=OperatingMode.SYNTHETIC_TWIN,
    )
    assert dec_sim.verdict == VerificationVerdict.PROCEED_LOW_RISK

    dec_live = evaluate_selective_policy(
        rob_safe,
        parameter_names=metric.parameter_names,
        state_report=StateCompletenessReport(completeness_score=0.98, financial_exposure=2000.0),
        regret=reg_safe,
        thresholds=thresholds,
        operating_mode=OperatingMode.SAP_LIVE,
    )
    assert dec_live.verdict == VerificationVerdict.PROCEED_WITH_APPROVAL

    # Domain certificate conversion check
    cert = rob_safe.to_domain_certificate(
        certificate_id="CERT-001",
        decision_id="DEC-001",
        metric=metric,
    )
    assert cert.is_certified_lower_bound is True
    assert cert.certificate_type == CertificateType.EXACT


@pytest.mark.unit
def test_procurement_problem_pwa_and_nonlinear_bridge_end_to_end() -> None:
    problem = ProcurementProblemInstance(
        instance_id="PROB-ROB-01",
        material_id="MAT-VALVE-01",
        required_quantity=100.0,
        on_hand_usable_units=20.0,
        holding_cost_per_unit_day=0.2,
        production_daily_capacity=50.0,
        production_disruption_cost_per_day=200.0,
        sales_due_date_days=8.0,
        late_penalty_per_day=1000.0,
        hard_sla_deadline_days=15.0,
        suppliers=(
            SupplierQuote(
                supplier_id="SUP-1",
                unit_price=50.0,
                normal_lead_time_days=6.0,
                lead_time_std_days=2.0,
                expedited_lead_time_days=4.0,
                expedite_unit_surcharge=25.0,
                shipping_cost_per_unit=2.0,
                switching_cost=0.0,
                min_order_quantity=20.0,
                max_capacity_units=120.0,
                is_incumbent=True,
            ),
            SupplierQuote(
                supplier_id="SUP-2",
                unit_price=60.0,
                normal_lead_time_days=5.0,
                expedited_lead_time_days=3.0,
                expedite_unit_surcharge=20.0,
                shipping_cost_per_unit=2.0,
                switching_cost=500.0,
                min_order_quantity=40.0,
                max_capacity_units=120.0,
                is_incumbent=False,
            ),
        ),
    )
    plans = generate_candidate_actions(problem)
    metric, x0, domain = default_procurement_metric(problem)
    pwa_models = build_procurement_pwa_models(problem, plans)
    nl_models = build_procurement_nonlinear_models(problem, plans)

    # Verify PWA exact cost & feasibility matches evaluate_allocation_plan at nominal and perturbed
    for delta in (np.array([0.0, 0.0]), np.array([3.5, -10.0]), np.array([8.0, 15.0])):
        x_p = x0 + delta
        for pwa, nl, plan in zip(pwa_models, nl_models, plans, strict=True):
            assert pwa.evaluate_cost(x_p) == pytest.approx(nl.evaluate_cost(x_p), abs=1e-4)
            assert pwa.is_feasible(x_p) == nl.is_feasible(x_p)
            if np.allclose(delta, 0.0):
                assert pwa.evaluate_cost(x_p) == pytest.approx(plan.deterministic_cost, abs=1e-4)
                assert pwa.is_feasible(x_p) == (
                    plan.feasibility_status == FeasibilityStatus.FEASIBLE
                )

    pwa_rob = solve_pwa_hinge_exact(pwa_models, x0, metric, domain=domain)
    assert pwa_rob.selected_action_id == "ACT-WAIT"
    assert pwa_rob.certificate_type == CertificateType.EXACT
    assert pwa_rob.radius > 0.0
    assert not pwa_rob.is_infinite_radius

    policy = evaluate_selective_policy(
        pwa_rob,
        parameter_names=metric.parameter_names,
        state_report=StateCompletenessReport(completeness_score=1.0),
    )
    assert policy.verdict in (
        VerificationVerdict.PROCEED_LOW_RISK,
        VerificationVerdict.ESCALATE_HUMAN,
    )

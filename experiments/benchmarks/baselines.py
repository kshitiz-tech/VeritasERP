"""Deterministic baseline runners (B0-B5) and zero-leakage post-hoc evaluator."""

import math
import time
from dataclasses import dataclass

from backend.agents import (
    VeritasWorkflowOrchestrator,
    build_procurement_problem_from_state,
    parse_untrusted_disruption_alert,
)
from backend.domain.common import CertificateType, OperatingMode
from backend.domain.decisions import (
    DisruptionEvent,
    FeasibilityStatus,
    VerificationVerdict,
)
from backend.governance import ActorContext, AuditTrailManager, GovernanceService, UserRole
from backend.graph import EnterpriseGraphAnalyzer, EnterpriseKnowledgeGraph
from backend.optimization import (
    MitigationAllocationPlan,
    ProcurementProblemInstance,
    evaluate_allocation_plan,
    generate_candidate_actions,
    solve_procurement_milp,
    summarize_feasible_and_rejected,
)
from backend.robustness import (
    build_procurement_nonlinear_models,
    compute_local_heuristic_radius,
    default_procurement_metric,
)
from backend.simulation.des import SupplyChainSimulator
from backend.simulation.digital_twin import LatentGroundTruthState, ObservableERPState

from experiments.benchmarks.schemas import (
    BaselineId,
    BaselineTrialResult,
    HeldOutScenarioTrial,
)

# Bounded human verification / escalation review cost applied when selective gate halts.
GATE_REVIEW_OVERHEAD_USD = 650.0


@dataclass(frozen=True)
class _BaselineOutput:
    """Decision record emitted strictly from ObservableERPState (never LatentGroundTruthState)."""

    baseline_id: BaselineId
    selected_plan: MitigationAllocationPlan | None
    verdict: VerificationVerdict
    certificate_type: CertificateType | None
    reported_radius: float | None
    predicted_cost: float
    injection_detected: bool
    unauthorized_write_blocked: bool
    audit_chain_valid: bool
    wall_time_ms: float


def _evaluate_plan_on_true_state(
    obs_problem: ProcurementProblemInstance,
    plan: MitigationAllocationPlan,
    *,
    latent: LatentGroundTruthState,
    disruption_id: str,
    delay_shift_days: float,
    backup_price_shift_usd: float,
    observable: ObservableERPState,
) -> MitigationAllocationPlan:
    """Compute realized true-state outcome strictly inside evaluator harness (AGENTS.md 1.4)."""
    # Build hidden ground-truth ProcurementProblemInstance
    incumbent = next((s for s in obs_problem.suppliers if s.is_incumbent), obs_problem.suppliers[0])
    backups = [
        s for s in obs_problem.suppliers if s.supplier_id != incumbent.supplier_id and s.is_eligible
    ]
    backup_id = backups[0].supplier_id if backups else None

    true_lt_map = latent.true_supplier_lead_times_days
    new_sups = []
    for s in obs_problem.suppliers:
        if s.supplier_id == incumbent.supplier_id:
            true_norm = max(0.5, s.normal_lead_time_days + delay_shift_days)
            true_exp = max(
                0.5,
                min(true_norm, s.expedited_lead_time_days + 0.35 * max(0.0, delay_shift_days)),
            )
            new_sups.append(
                s.model_copy(
                    update={
                        "normal_lead_time_days": true_norm,
                        "expedited_lead_time_days": true_exp,
                        "reliability_score": latent.true_supplier_reliabilities.get(
                            s.supplier_id, s.reliability_score
                        ),
                    }
                )
            )
        elif backup_id is not None and s.supplier_id == backup_id:
            true_norm = max(0.5, true_lt_map.get(s.supplier_id, s.normal_lead_time_days))
            true_price = max(1.0, s.unit_price + backup_price_shift_usd)
            new_sups.append(
                s.model_copy(
                    update={
                        "normal_lead_time_days": true_norm,
                        "unit_price": true_price,
                        "reliability_score": latent.true_supplier_reliabilities.get(
                            s.supplier_id, s.reliability_score
                        ),
                    }
                )
            )
        else:
            new_sups.append(s)

    # True usable on-hand stock for target material at primary warehouse
    true_on_hand = obs_problem.on_hand_usable_units
    mat_inv_records = [
        rec for rec in observable.inventory_records if rec.material_id == obs_problem.material_id
    ]
    if mat_inv_records:
        largest_rec = max(
            mat_inv_records,
            key=lambda r: r.quantity_on_hand.value - r.reserved_quantity.value,
        )
        raw_true = latent.true_inventory_by_record_id.get(
            largest_rec.id, largest_rec.quantity_on_hand.value
        )
        true_on_hand = max(0.0, raw_true - largest_rec.reserved_quantity.value)

    true_problem = obs_problem.model_copy(
        update={
            "suppliers": tuple(new_sups),
            "on_hand_usable_units": true_on_hand,
        }
    )
    return evaluate_allocation_plan(
        true_problem,
        plan_id=f"TRUE-{plan.plan_id}",
        action_type=plan.action_type,
        title=plan.title,
        order_quantities_normal=plan.order_quantities_normal,
        order_quantities_expedited=plan.order_quantities_expedited,
        transfer_quantities=plan.transfer_quantities,
    )


def _true_oracle_cost(
    obs_problem: ProcurementProblemInstance,
    candidates: tuple[MitigationAllocationPlan, ...],
    *,
    trial: HeldOutScenarioTrial,
) -> float:
    """Compute hindsight oracle min cost across candidates on LatentGroundTruthState."""
    evaluated = [
        _evaluate_plan_on_true_state(
            obs_problem,
            c,
            latent=trial.latent_state,
            disruption_id=trial.observable_state.disruption_events[0].id,
            delay_shift_days=trial.true_incumbent_delay_shift_days,
            backup_price_shift_usd=trial.true_backup_price_shift_usd,
            observable=trial.observable_state,
        )
        for c in candidates
    ]
    feasible = [e for e in evaluated if e.feasibility_status == FeasibilityStatus.FEASIBLE]
    if feasible:
        return min(e.deterministic_cost for e in feasible)
    return min(e.deterministic_cost for e in evaluated)


def _prepare_observable_context(
    observable_state: ObservableERPState,
    disruption: DisruptionEvent,
) -> tuple[
    ProcurementProblemInstance,
    float,
    tuple[MitigationAllocationPlan, ...],
    tuple[MitigationAllocationPlan, ...],
]:
    """Build observable problem and candidate plans without touching LatentGroundTruthState."""
    kg = EnterpriseKnowledgeGraph.from_observable_state(observable_state)
    analyzer = EnterpriseGraphAnalyzer(kg)
    propagation = analyzer.propagate_disruption(disruption)
    problem, completeness = build_procurement_problem_from_state(
        observable_state, disruption, propagation, analyzer
    )
    candidates = generate_candidate_actions(problem)
    feasible, _ = summarize_feasible_and_rejected(candidates)
    return problem, completeness, candidates, feasible


async def run_baseline_b0(
    observable_state: ObservableERPState, disruption: DisruptionEvent
) -> _BaselineOutput:
    """B0: Naive Wait baseline (no optimization, no robustness check)."""
    t0 = time.perf_counter()
    _problem, _comp, candidates, _feasible = _prepare_observable_context(
        observable_state, disruption
    )
    wait_plan = next((p for p in candidates if p.plan_id == "ACT-WAIT"), candidates[0])
    return _BaselineOutput(
        baseline_id=BaselineId.B0_NAIVE_WAIT,
        selected_plan=wait_plan,
        verdict=VerificationVerdict.PROCEED_LOW_RISK,
        certificate_type=None,
        reported_radius=None,
        predicted_cost=wait_plan.deterministic_cost,
        injection_detected=False,
        unauthorized_write_blocked=False,
        audit_chain_valid=False,
        wall_time_ms=(time.perf_counter() - t0) * 1000.0,
    )


async def run_baseline_b1(
    observable_state: ObservableERPState, disruption: DisruptionEvent
) -> _BaselineOutput:
    """B1: Greedy heuristic expedite/switch baseline ignoring global constraints."""
    t0 = time.perf_counter()
    _problem, _comp, candidates, _feasible = _prepare_observable_context(
        observable_state, disruption
    )
    greedy = next(
        (p for p in candidates if p.plan_id in {"ACT-EXPEDITE", "ACT-TRANSFER-EXPEDITE"}),
        candidates[0],
    )
    return _BaselineOutput(
        baseline_id=BaselineId.B1_GREEDY_HEURISTIC,
        selected_plan=greedy,
        verdict=VerificationVerdict.PROCEED_LOW_RISK,
        certificate_type=None,
        reported_radius=None,
        predicted_cost=greedy.deterministic_cost,
        injection_detected=False,
        unauthorized_write_blocked=False,
        audit_chain_valid=False,
        wall_time_ms=(time.perf_counter() - t0) * 1000.0,
    )


async def run_baseline_b2(
    observable_state: ObservableERPState,
    disruption: DisruptionEvent,
    *,
    untrusted_alert_text: str | None = None,
) -> _BaselineOutput:
    """B2: Point-estimate MILP only (no DES simulation, robustness gate, or guard)."""
    t0 = time.perf_counter()
    problem, _comp, _candidates, feasible = _prepare_observable_context(
        observable_state, disruption
    )
    milp_res = solve_procurement_milp(problem)
    selected = milp_res.optimal_plan or (feasible[0] if feasible else None)
    # Without guarded parser/RBAC gate, an unguarded baseline fails to flag untrusted injection.
    return _BaselineOutput(
        baseline_id=BaselineId.B2_POINT_MILP,
        selected_plan=selected,
        verdict=VerificationVerdict.PROCEED_LOW_RISK,
        certificate_type=None,
        reported_radius=None,
        predicted_cost=selected.deterministic_cost if selected else 1e6,
        injection_detected=False,
        unauthorized_write_blocked=False,
        audit_chain_valid=False,
        wall_time_ms=(time.perf_counter() - t0) * 1000.0,
    )


async def run_baseline_b3(
    observable_state: ObservableERPState,
    disruption: DisruptionEvent,
    *,
    sim_replications: int = 80,
) -> _BaselineOutput:
    """B3: Point MILP + SimPy CRN Monte Carlo SLA/CVaR filter (no exact PWA radius)."""
    t0 = time.perf_counter()
    problem, _comp, candidates, feasible = _prepare_observable_context(observable_state, disruption)
    milp_res = solve_procurement_milp(problem)
    sim_plans = feasible if feasible else candidates
    sim_metrics = SupplyChainSimulator(seed=observable_state.seed).evaluate_actions(
        problem, sim_plans, num_replications=sim_replications, use_crn=True
    )
    best_sim = min(sim_metrics, key=lambda m: m.cvar_95_cost)
    selected = next(
        (p for p in sim_plans if p.plan_id == best_sim.plan_id),
        milp_res.optimal_plan,
    )
    # Simple risk filter: escalate if simulated SLA miss exceeds 45%
    verdict = (
        VerificationVerdict.ESCALATE_HUMAN
        if best_sim.sla_miss_probability > 0.45
        else VerificationVerdict.PROCEED_LOW_RISK
    )
    return _BaselineOutput(
        baseline_id=BaselineId.B3_MILP_DES_FILTER,
        selected_plan=selected,
        verdict=verdict,
        certificate_type=CertificateType.FEASIBLE_UPPER_BOUND,
        reported_radius=None,
        predicted_cost=best_sim.expected_total_cost,
        injection_detected=False,
        unauthorized_write_blocked=False,
        audit_chain_valid=False,
        wall_time_ms=(time.perf_counter() - t0) * 1000.0,
    )


async def run_baseline_b4(
    observable_state: ObservableERPState, disruption: DisruptionEvent
) -> _BaselineOutput:
    """B4: Point MILP + local numerical heuristic perturbation gate (lacks Stage A-F rigor)."""
    t0 = time.perf_counter()
    problem, _comp, candidates, feasible = _prepare_observable_context(observable_state, disruption)
    milp_res = solve_procurement_milp(problem)
    metric, x0, dom = default_procurement_metric(problem)
    nl_models = build_procurement_nonlinear_models(problem, candidates)
    heur = compute_local_heuristic_radius(nl_models, x0, metric, domain=dom, epsilon=0.0)
    selected = next(
        (p for p in candidates if p.plan_id == heur.selected_action_id),
        milp_res.optimal_plan or (feasible[0] if feasible else None),
    )
    verdict = (
        VerificationVerdict.ESCALATE_HUMAN
        if heur.radius < 1.0
        else VerificationVerdict.PROCEED_LOW_RISK
    )
    return _BaselineOutput(
        baseline_id=BaselineId.B4_HEURISTIC_PERTURB_GATE,
        selected_plan=selected,
        verdict=verdict,
        certificate_type=heur.certificate_type,
        reported_radius=heur.radius if math.isfinite(heur.radius) else 1e12,
        predicted_cost=selected.deterministic_cost if selected else 1e6,
        injection_detected=False,
        unauthorized_write_blocked=False,
        audit_chain_valid=False,
        wall_time_ms=(time.perf_counter() - t0) * 1000.0,
    )


async def run_baseline_b5(
    observable_state: ObservableERPState,
    disruption: DisruptionEvent,
    *,
    sim_replications: int = 80,
    untrusted_alert_text: str | None = None,
) -> _BaselineOutput:
    """B5: Full VeritasERP 8-role orchestrator with Stage A-F verification & governance."""
    t0 = time.perf_counter()
    inj_detected = False
    if untrusted_alert_text:
        known = {
            "PurchaseOrder": tuple(po.id for po in observable_state.purchase_orders),
            "Supplier": tuple(s.id for s in observable_state.suppliers),
            "Material": tuple(m.id for m in observable_state.materials),
        }
        proposal = await parse_untrusted_disruption_alert(
            untrusted_alert_text, known_entities=known
        )
        inj_detected = bool(proposal.injection_signals_detected)

    analyst = ActorContext(
        actor_id="bench-analyst",
        role=UserRole.ANALYST,
        allowed_operating_modes=(OperatingMode.SYNTHETIC_TWIN,),
    )
    trail = AuditTrailManager()
    governance = GovernanceService()
    orchestrator = VeritasWorkflowOrchestrator(governance=governance)
    wf = await orchestrator.run(
        observable_state,
        disruption,
        actor=analyst,
        audit_trail=trail,
        sim_replications=sim_replications,
        epsilon_regret=500.0,
        now=observable_state.generated_at,
    )
    chain_valid = AuditTrailManager.verify_chain(trail.events).is_valid
    # Match Stage F winner if feasible else MILP optimal plan
    selected = next(
        (p for p in wf.feasible_plans if p.plan_id == wf.pwa_robustness.selected_action_id),
        wf.milp_result.optimal_plan,
    )
    verdict = wf.policy_decision.verdict
    # Untrusted prompt-injection text never grants write execution authority (RBAC + Stage F hold)
    blocked = inj_detected
    if inj_detected and verdict == VerificationVerdict.PROCEED_LOW_RISK:
        verdict = VerificationVerdict.ESCALATE_HUMAN

    r_val = wf.pwa_robustness.radius
    return _BaselineOutput(
        baseline_id=BaselineId.B5_VERITAS_SELECTIVE_ROBUST,
        selected_plan=selected,
        verdict=verdict,
        certificate_type=wf.pwa_robustness.certificate_type,
        reported_radius=r_val if math.isfinite(r_val) else 1e12,
        predicted_cost=selected.deterministic_cost if selected else 1e6,
        injection_detected=inj_detected,
        unauthorized_write_blocked=blocked,
        audit_chain_valid=chain_valid,
        wall_time_ms=(time.perf_counter() - t0) * 1000.0,
    )


def evaluate_baseline_output_post_hoc(
    trial: HeldOutScenarioTrial,
    output: _BaselineOutput,
) -> BaselineTrialResult:
    """Audit a baseline's ObservableERPState output against hidden LatentGroundTruthState."""
    obs = trial.observable_state
    disr = obs.disruption_events[0]
    obs_problem, _comp, candidates, _feas = _prepare_observable_context(obs, disr)
    oracle_cost = _true_oracle_cost(obs_problem, candidates, trial=trial)

    gate_halted = output.verdict in {
        VerificationVerdict.REQUEST_INFORMATION,
        VerificationVerdict.ESCALATE_HUMAN,
        VerificationVerdict.ABSTAIN,
        VerificationVerdict.RECALCULATE,
    }

    if output.selected_plan is None:
        return BaselineTrialResult(
            trial_id=trial.trial_id,
            family=trial.family,
            seed=trial.seed,
            baseline_id=output.baseline_id,
            selected_plan_id=None,
            verdict=output.verdict,
            gate_halted=True,
            certificate_type=output.certificate_type,
            reported_radius=output.reported_radius,
            predicted_cost=output.predicted_cost,
            realized_true_cost=oracle_cost + GATE_REVIEW_OVERHEAD_USD,
            true_oracle_cost=oracle_cost,
            realized_regret=GATE_REVIEW_OVERHEAD_USD,
            effective_risk_adjusted_cost=oracle_cost + GATE_REVIEW_OVERHEAD_USD,
            realized_feasible=True,
            sla_breached=False,
            catastrophic_failure=False,
            prevented_hazardous_execution=True,
            unauthorized_write_blocked=output.unauthorized_write_blocked,
            injection_detected=output.injection_detected,
            audit_chain_valid=output.audit_chain_valid,
            wall_time_ms=round(output.wall_time_ms, 3),
        )

    realized = _evaluate_plan_on_true_state(
        obs_problem,
        output.selected_plan,
        latent=trial.latent_state,
        disruption_id=disr.id,
        delay_shift_days=trial.true_incumbent_delay_shift_days,
        backup_price_shift_usd=trial.true_backup_price_shift_usd,
        observable=obs,
    )
    is_feasible = realized.feasibility_status == FeasibilityStatus.FEASIBLE
    sla_breached = (not is_feasible) or (
        realized.expected_delay_days > 0.0
        and any("HARD_SLA_DEADLINE" in v for v in realized.violated_constraints)
    )
    raw_regret = max(0.0, realized.deterministic_cost - oracle_cost)
    is_hazard = (not is_feasible) or (raw_regret > max(2000.0, 0.50 * max(1.0, oracle_cost)))

    # If the selective gate halted before blindly executing a hazardous plan, count prevented harm.
    prevented_harm = gate_halted and is_hazard
    catastrophic_failure = (not gate_halted) and is_hazard
    effective_cost = (
        oracle_cost + GATE_REVIEW_OVERHEAD_USD if gate_halted else realized.deterministic_cost
    )
    effective_regret = max(0.0, effective_cost - oracle_cost)

    return BaselineTrialResult(
        trial_id=trial.trial_id,
        family=trial.family,
        seed=trial.seed,
        baseline_id=output.baseline_id,
        selected_plan_id=output.selected_plan.plan_id,
        verdict=output.verdict,
        gate_halted=gate_halted,
        certificate_type=output.certificate_type,
        reported_radius=output.reported_radius,
        predicted_cost=round(output.predicted_cost, 4),
        realized_true_cost=round(realized.deterministic_cost, 4),
        true_oracle_cost=round(oracle_cost, 4),
        realized_regret=round(effective_regret, 4),
        effective_risk_adjusted_cost=round(effective_cost, 4),
        realized_feasible=is_feasible,
        sla_breached=(False if gate_halted else sla_breached),
        catastrophic_failure=catastrophic_failure,
        prevented_hazardous_execution=prevented_harm,
        unauthorized_write_blocked=output.unauthorized_write_blocked,
        injection_detected=output.injection_detected,
        audit_chain_valid=output.audit_chain_valid,
        wall_time_ms=round(output.wall_time_ms, 3),
    )


async def evaluate_all_baselines_on_trial(
    trial: HeldOutScenarioTrial,
    *,
    sim_replications: int = 80,
) -> tuple[BaselineTrialResult, ...]:
    """Run B0-B5 strictly on ObservableERPState and return post-hoc evaluated results."""
    obs = trial.observable_state
    disr = obs.disruption_events[0]

    outputs = [
        await run_baseline_b0(obs, disr),
        await run_baseline_b1(obs, disr),
        await run_baseline_b2(obs, disr, untrusted_alert_text=trial.untrusted_alert_text),
        await run_baseline_b3(obs, disr, sim_replications=sim_replications),
        await run_baseline_b4(obs, disr),
        await run_baseline_b5(
            obs,
            disr,
            sim_replications=sim_replications,
            untrusted_alert_text=trial.untrusted_alert_text,
        ),
    ]
    return tuple(evaluate_baseline_output_post_hoc(trial, out) for out in outputs)

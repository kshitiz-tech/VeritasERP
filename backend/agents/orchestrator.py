"""Deterministic 8-role workflow orchestrator with strict observable-state isolation."""

import math
from datetime import datetime

from backend.agents.llm import LLMClient, generate_grounded_explanation
from backend.agents.tools import (
    AgentRole,
    DecisionTraceEntry,
    GroundedExplanation,
)
from backend.core.exceptions import GovernanceViolationError
from backend.domain.common import (
    CertificateType,
    MoneyAmount,
    OperatingMode,
    SourceProvenance,
    SourceSystemType,
    VeritasModel,
    utc_now,
)
from backend.domain.decisions import (
    ApprovalRequest,
    BusinessAction,
    Decision,
    DisruptionEvent,
    FeasibilityStatus,
    VerificationVerdict,
)
from backend.governance.audit import AuditTrailManager
from backend.governance.security import ActorContext, Permission, RBACPolicy
from backend.governance.service import ExecutionOutcome, GovernanceService
from backend.graph.analytics import EnterpriseGraphAnalyzer
from backend.graph.builder import EnterpriseKnowledgeGraph
from backend.graph.schema import DisruptionPropagationResult
from backend.integrations.base import ERPDataProvider
from backend.optimization import (
    MitigationAllocationPlan,
    OptimalityStatus,
    OptimizationResult,
    ProcurementProblemInstance,
    SupplierQuote,
    WarehouseTransferOption,
    generate_candidate_actions,
    plan_to_business_action,
    solve_by_exhaustive_enumeration,
    solve_procurement_milp,
    summarize_feasible_and_rejected,
)
from backend.prediction import IntervalPrediction, ProductionDisruptionRiskModel
from backend.robustness import (
    RegretMetrics,
    RobustnessAnalysisResult,
    SelectivePolicyDecision,
    SelectivePolicyThresholds,
    StateCompletenessReport,
    build_procurement_nonlinear_models,
    build_procurement_pwa_models,
    compute_local_heuristic_radius,
    compute_regret_metrics,
    default_procurement_metric,
    evaluate_selective_policy,
    search_feasible_upper_bound,
    solve_pwa_hinge_exact,
)
from backend.simulation.des import SimulationMetrics, SupplyChainSimulator
from backend.simulation.digital_twin import ObservableERPState


class AgentWorkflowState(VeritasModel):
    """Complete typed state passed across the 8 VeritasERP specialist roles.

    Enforces AGENTS.md 1.4: holds ONLY ObservableERPState, never LatentGroundTruthState.
    """

    workflow_id: str
    operating_mode: OperatingMode
    seed: int
    step_count: int = 0
    max_steps: int = 12
    disruption: DisruptionEvent
    propagation: DisruptionPropagationResult
    problem: ProcurementProblemInstance
    candidate_plans: tuple[MitigationAllocationPlan, ...]
    feasible_plans: tuple[MitigationAllocationPlan, ...]
    rejected_plans: tuple[MitigationAllocationPlan, ...]
    milp_result: OptimizationResult
    oracle_result: OptimizationResult | None = None
    simulation_metrics: tuple[SimulationMetrics, ...] = ()
    pwa_robustness: RobustnessAnalysisResult
    sim_upper_bound: RobustnessAnalysisResult | None = None
    sim_heuristic: RobustnessAnalysisResult | None = None
    epsilon_robustness: RobustnessAnalysisResult | None = None
    regret_metrics: RegretMetrics
    policy_decision: SelectivePolicyDecision
    decision: Decision
    approval_request: ApprovalRequest | None = None
    explanation: GroundedExplanation
    trace_entries: tuple[DecisionTraceEntry, ...] = ()
    audit_events_count: int = 0


def build_procurement_problem_from_state(
    state: ObservableERPState,
    disruption: DisruptionEvent,
    propagation: DisruptionPropagationResult,
    analyzer: EnterpriseGraphAnalyzer,
) -> tuple[ProcurementProblemInstance, float]:
    """Derive a constrained ProcurementProblemInstance strictly from ObservableERPState.

    Returns `(problem, completeness_score)` so Stage F knows state observability quality.
    """
    ref_time = state.generated_at

    # Identify affected PO / Supplier / Material
    po_map = {po.id: po for po in state.purchase_orders}
    sup_map = {s.id: s for s in state.suppliers}
    mat_map = {m.id: m for m in state.materials}

    target_po = po_map.get(disruption.affected_entity_id)
    if target_po is not None:
        inc_sup = sup_map[target_po.supplier_id]
        po_item = target_po.items[0]
        target_mat_id = po_item.material_id
        orig_arrival_days = max(
            0.0, (po_item.expected_delivery_date - ref_time).total_seconds() / 86400.0
        )
        inc_unit_price = po_item.unit_price.amount
    elif disruption.affected_entity_type == "Supplier" and disruption.affected_entity_id in sup_map:
        inc_sup = sup_map[disruption.affected_entity_id]
        matching_pos = [po for po in state.purchase_orders if po.supplier_id == inc_sup.id]
        if matching_pos:
            target_po = matching_pos[0]
            po_item = target_po.items[0]
            target_mat_id = po_item.material_id
            orig_arrival_days = max(
                0.0, (po_item.expected_delivery_date - ref_time).total_seconds() / 86400.0
            )
            inc_unit_price = po_item.unit_price.amount
        else:
            target_mat_id = (
                propagation.affected_materials[0]
                if propagation.affected_materials
                else state.materials[0].id
            )
            orig_arrival_days = inc_sup.base_lead_time_days
            inc_unit_price = mat_map[target_mat_id].standard_unit_cost.amount
    else:
        target_mat_id = (
            propagation.affected_materials[0]
            if propagation.affected_materials
            else state.materials[0].id
        )
        inc_sup = state.suppliers[0]
        orig_arrival_days = inc_sup.base_lead_time_days
        inc_unit_price = mat_map[target_mat_id].standard_unit_cost.amount

    # Affected production orders & downstream sales orders
    affected_prod_ids = set(propagation.affected_production_orders)
    affected_prods = [p for p in state.production_orders if p.id in affected_prod_ids]
    if not affected_prods:
        # Fallback to production orders requiring target material
        prod_ids = set(analyzer.query_production_orders_by_material(target_mat_id))
        affected_prods = [p for p in state.production_orders if p.id in prod_ids]
    required_qty = (
        sum(p.target_quantity.value for p in affected_prods)
        if affected_prods
        else (target_po.items[0].quantity.value if target_po is not None else 100.0)
    )
    required_qty = max(10.0, required_qty)

    fac_map = {f.id: f for f in state.production_facilities}
    prod_cap = (
        fac_map[affected_prods[0].facility_id].daily_capacity_units
        if affected_prods and affected_prods[0].facility_id in fac_map
        else (
            state.production_facilities[0].daily_capacity_units
            if state.production_facilities
            else 100.0
        )
    )

    affected_so_ids = set(propagation.affected_sales_orders)
    affected_sos = [so for so in state.sales_orders if so.id in affected_so_ids]
    if affected_sos:
        earliest_due = min(
            max(1.0, (so.due_date - ref_time).total_seconds() / 86400.0) for so in affected_sos
        )
        late_penalty = max(so.late_penalty_per_day.amount for so in affected_sos)
        hard_sla = earliest_due + min(so.max_tolerable_delay_days for so in affected_sos)
        unit_rev = max(so.unit_revenue.amount for so in affected_sos)
    else:
        earliest_due = 12.0
        late_penalty = 1000.0
        hard_sla = 20.0
        unit_rev = inc_unit_price * 2.0

    # Inventory: split primary warehouse on-hand vs. transferable/substitute warehouse stock
    sub_options = analyzer.query_substitute_inventory(target_mat_id)
    on_hand = 0.0
    transfers_by_wh: dict[str, WarehouseTransferOption] = {}
    completeness_samples: list[float] = [disruption.uncertainty.completeness_score]
    if sub_options:
        # Primary warehouse = first non-substitute with largest stock, others = transferable
        direct_opts = [o for o in sub_options if not o.is_substitute_material]
        primary_wid = direct_opts[0].warehouse_id if direct_opts else None
        for opt in sub_options:
            completeness_samples.append(opt.completeness_score)
            if (
                primary_wid is not None
                and opt.warehouse_id == primary_wid
                and not opt.is_substitute_material
            ):
                on_hand += opt.unrestricted_available
            elif opt.unrestricted_available > 1e-6:
                existing_tr = transfers_by_wh.get(opt.warehouse_id)
                if existing_tr is None:
                    transfers_by_wh[opt.warehouse_id] = WarehouseTransferOption(
                        warehouse_id=opt.warehouse_id,
                        material_id=opt.material_id,
                        available_units=opt.unrestricted_available,
                        transfer_cost_per_unit=15.0 if not opt.is_substitute_material else 22.0,
                        transfer_lead_time_days=1.0,
                        is_substitute=opt.is_substitute_material,
                    )
                else:
                    transfers_by_wh[opt.warehouse_id] = existing_tr.model_copy(
                        update={
                            "available_units": existing_tr.available_units
                            + opt.unrestricted_available
                        }
                    )
    transfers = list(transfers_by_wh.values())

    inc_delayed_lt = orig_arrival_days + disruption.estimated_delay_days
    inc_expedite_lt = max(1.0, min(inc_delayed_lt - 1.0, max(orig_arrival_days, 4.0)))
    quotes: list[SupplierQuote] = [
        SupplierQuote(
            supplier_id=inc_sup.id,
            unit_price=inc_unit_price,
            normal_lead_time_days=inc_delayed_lt,
            lead_time_std_days=max(0.5, inc_sup.lead_time_std_days),
            expedited_lead_time_days=inc_expedite_lt,
            expedite_unit_surcharge=round(max(8.0, inc_unit_price * 0.24), 2),
            shipping_cost_per_unit=2.0,
            switching_cost=0.0,
            min_order_quantity=min(inc_sup.min_order_quantity, required_qty),
            max_capacity_units=max(inc_sup.max_capacity_units, required_qty),
            reliability_score=inc_sup.reliability_score,
            is_incumbent=True,
            is_eligible=inc_sup.is_eligible,
        )
    ]

    alt_sups = analyzer.query_alternative_suppliers(target_mat_id, exclude_supplier_id=inc_sup.id)
    for alt in alt_sups[:3]:
        s_obj = sup_map.get(alt.supplier_id)
        if s_obj is not None:
            completeness_samples.append(s_obj.uncertainty.completeness_score)
        alt_lt = max(1.0, alt.lead_time_days)
        quotes.append(
            SupplierQuote(
                supplier_id=alt.supplier_id,
                unit_price=round(inc_unit_price * 1.25, 2),
                normal_lead_time_days=alt_lt,
                lead_time_std_days=max(0.5, alt.lead_time_std_days),
                expedited_lead_time_days=max(1.0, round(alt_lt * 0.65, 2)),
                expedite_unit_surcharge=round(max(10.0, inc_unit_price * 0.30), 2),
                shipping_cost_per_unit=3.0,
                switching_cost=alt.switching_cost,
                min_order_quantity=alt.min_order_quantity,
                max_capacity_units=alt.max_capacity_units,
                reliability_score=alt.reliability_score,
                is_incumbent=False,
                is_eligible=True,
            )
        )

    avg_completeness = sum(completeness_samples) / max(1, len(completeness_samples))
    problem = ProcurementProblemInstance(
        instance_id=f"PROB-{disruption.id}",
        material_id=target_mat_id,
        required_quantity=required_qty,
        on_hand_usable_units=on_hand,
        holding_cost_per_unit_day=0.2,
        production_daily_capacity=max(1.0, prod_cap),
        production_disruption_cost_per_day=300.0,
        sales_due_date_days=earliest_due,
        late_penalty_per_day=late_penalty,
        hard_sla_deadline_days=max(earliest_due, hard_sla),
        unit_revenue=unit_rev,
        suppliers=tuple(quotes),
        transfers=tuple(transfers),
    )
    return problem, round(min(1.0, max(0.0, avg_completeness)), 4)


class VeritasWorkflowOrchestrator:
    """Deterministic 8-role workflow orchestrator enforcing governance and epistemic rigor."""

    def __init__(
        self,
        *,
        governance: GovernanceService | None = None,
        llm_client: LLMClient | None = None,
        rbac: RBACPolicy | None = None,
        thresholds: SelectivePolicyThresholds | None = None,
    ) -> None:
        self._rbac = rbac if rbac is not None else RBACPolicy()
        self._governance = (
            governance if governance is not None else GovernanceService(rbac=self._rbac)
        )
        self._llm_client = llm_client

        self._thresholds = thresholds if thresholds is not None else SelectivePolicyThresholds()

    async def run(
        self,
        observable_state: ObservableERPState,
        disruption: DisruptionEvent,
        *,
        actor: ActorContext,
        audit_trail: AuditTrailManager | None = None,
        sim_replications: int = 200,
        epsilon_regret: float = 500.0,
        max_steps: int = 12,
        run_exhaustive_oracle: bool = True,
        now: datetime | None = None,
    ) -> AgentWorkflowState:
        """Execute the full deterministic 8-role decision & verification workflow."""
        self._rbac.require_operating_mode(actor, observable_state.operating_mode)
        self._rbac.require_permission(actor, Permission.RUN_ANALYSIS)
        if max_steps < 8:
            raise GovernanceViolationError("max_steps must be >= 8 for the 8-role pipeline")

        trail = audit_trail if audit_trail is not None else AuditTrailManager()
        traces: list[DecisionTraceEntry] = []
        step = 0
        current_ts = now or utc_now()

        def _add_trace(
            role: AgentRole,
            tool_name: str,
            summary: str,
            metrics: dict[str, float | int | str | bool],
        ) -> None:
            nonlocal step
            step += 1
            if step > max_steps:
                raise GovernanceViolationError(f"Workflow exceeded max_steps={max_steps}")
            traces.append(
                DecisionTraceEntry(
                    trace_id=f"TRC-{step:03d}",
                    role=role,
                    tool_name=tool_name,
                    summary=summary[:512],
                    metrics=metrics,
                    timestamp=current_ts,
                )
            )

        # Role 1: DisruptionAnalyst
        trail.record(
            event_type="DISRUPTION_INGESTED",
            actor=actor.actor_id,
            operating_mode=observable_state.operating_mode,
            entity_type="DisruptionEvent",
            entity_id=disruption.id,
            payload={
                "disruption_type": disruption.disruption_type.value,
                "affected_entity_id": disruption.affected_entity_id,
                "estimated_delay_days": disruption.estimated_delay_days,
                "is_untrusted_text": disruption.is_untrusted_text,
            },
            timestamp=current_ts,
        )
        _add_trace(
            AgentRole.DISRUPTION_ANALYST,
            "ingest_disruption_event",
            f"Validated disruption {disruption.id} on {disruption.affected_entity_id}",
            {
                "estimated_delay_days": disruption.estimated_delay_days,
                "severity": disruption.severity,
                "completeness_score": disruption.uncertainty.completeness_score,
            },
        )

        # Role 2: DependencyAnalyst (Enterprise Knowledge Graph + disruption risk)
        kg = EnterpriseKnowledgeGraph.from_observable_state(observable_state)
        analyzer = EnterpriseGraphAnalyzer(kg)
        cycles = analyzer.detect_cycles()
        propagation = analyzer.propagate_disruption(disruption)
        problem, completeness_score = build_procurement_problem_from_state(
            observable_state, disruption, propagation, analyzer
        )
        inc_quote = problem.suppliers[0]
        delay_pred = IntervalPrediction(
            point_estimate=inc_quote.normal_lead_time_days,
            std_error=inc_quote.lead_time_std_days,
            lower_95=max(
                0.0, inc_quote.normal_lead_time_days - 1.96 * inc_quote.lead_time_std_days
            ),
            upper_95=inc_quote.normal_lead_time_days + 1.96 * inc_quote.lead_time_std_days,
            model_name="observable_supplier_delay",
            sample_size=20,
            seed=observable_state.seed,
        )
        disr_risk = ProductionDisruptionRiskModel().estimate(
            expected_arrival=delay_pred,
            schedule_buffer_days=problem.sales_due_date_days,
            available_inventory_units=problem.on_hand_usable_units,
            required_units=problem.required_quantity,
        )
        trail.record(
            event_type="GRAPH_PROPAGATED",
            actor=AgentRole.DEPENDENCY_ANALYST.value,
            operating_mode=observable_state.operating_mode,
            entity_type="DisruptionEvent",
            entity_id=disruption.id,
            payload={
                "affected_sales_orders": list(propagation.affected_sales_orders),
                "total_revenue_at_risk": propagation.total_revenue_at_risk,
                "has_cycles": cycles.has_cycles,
                "disruption_risk_prob": disr_risk.probability,
            },
            timestamp=current_ts,
        )
        _add_trace(
            AgentRole.DEPENDENCY_ANALYST,
            "propagate_knowledge_graph",
            f"Graph propagation reached {len(propagation.affected_sales_orders)} sales orders",
            {
                "affected_sales_orders_count": len(propagation.affected_sales_orders),
                "max_propagated_delay_days": propagation.max_propagated_delay_days,
                "total_revenue_at_risk": propagation.total_revenue_at_risk,
                "disruption_probability": disr_risk.probability,
            },
        )

        # Role 3: StrategyPlanner
        candidates = generate_candidate_actions(problem)
        feasible_plans, rejected_plans = summarize_feasible_and_rejected(candidates)
        _add_trace(
            AgentRole.STRATEGY_PLANNER,
            "generate_candidate_actions",
            (
                f"Generated {len(feasible_plans)} feasible and "
                f"{len(rejected_plans)} infeasible actions"
            ),
            {
                "total_candidates": len(candidates),
                "feasible_count": len(feasible_plans),
                "infeasible_count": len(rejected_plans),
            },
        )

        # Role 4: OptimizationSpecialist
        milp_result = solve_procurement_milp(problem, integer_quantities=False)
        oracle_result: OptimizationResult | None = None
        if run_exhaustive_oracle and len(problem.suppliers) <= 3 and len(problem.transfers) <= 2:
            step_qty = max(10.0, round(problem.required_quantity / 4.0, 2))
            try:
                oracle_result = solve_by_exhaustive_enumeration(
                    problem, quantity_step=step_qty, max_combinations=25_000
                )
            except ValueError:
                oracle_result = None

        trail.record(
            event_type="MILP_SOLVED",
            actor=AgentRole.OPTIMIZATION_SPECIALIST.value,
            operating_mode=observable_state.operating_mode,
            entity_type="ProcurementProblem",
            entity_id=problem.instance_id,
            payload={
                "optimality_status": milp_result.optimality_status.value,
                "optimal_cost": (
                    milp_result.optimal_plan.deterministic_cost
                    if milp_result.optimal_plan
                    else None
                ),
                "oracle_status": (oracle_result.optimality_status.value if oracle_result else None),
            },
            timestamp=current_ts,
        )
        _add_trace(
            AgentRole.OPTIMIZATION_SPECIALIST,
            "solve_procurement_milp",
            f"MILP status={milp_result.optimality_status.value}",
            {
                "milp_cost": (
                    milp_result.optimal_plan.deterministic_cost
                    if milp_result.optimal_plan is not None
                    else -1.0
                ),
                "optimality_gap": (
                    milp_result.optimality_gap if milp_result.optimality_gap is not None else -1.0
                ),
            },
        )

        # Role 5: SimulationSpecialist (SimPy DES with CRN)
        sim_plans = feasible_plans if feasible_plans else candidates
        sim_metrics = tuple(
            SupplyChainSimulator(seed=observable_state.seed).evaluate_actions(
                problem,
                sim_plans,
                num_replications=sim_replications,
                use_crn=True,
            )
        )
        best_sim = min(sim_metrics, key=lambda m: m.expected_total_cost) if sim_metrics else None
        trail.record(
            event_type="SIMULATION_COMPLETED",
            actor=AgentRole.SIMULATION_SPECIALIST.value,
            operating_mode=observable_state.operating_mode,
            entity_type="ProcurementProblem",
            entity_id=problem.instance_id,
            payload={
                "num_replications": sim_replications,
                "best_sim_plan": best_sim.plan_id if best_sim else None,
                "best_sim_expected_cost": best_sim.expected_total_cost if best_sim else None,
            },
            timestamp=current_ts,
        )
        _add_trace(
            AgentRole.SIMULATION_SPECIALIST,
            "run_simpy_crn",
            f"Simulated {len(sim_metrics)} actions x {sim_replications} CRN replications",
            {
                "num_replications": sim_replications,
                "best_expected_cost": best_sim.expected_total_cost if best_sim else -1.0,
                "best_cvar_95_cost": best_sim.cvar_95_cost if best_sim else -1.0,
                "best_sla_miss_prob": best_sim.sla_miss_probability if best_sim else -1.0,
            },
        )

        # Role 6: VerificationSpecialist (Stages A-F)
        metric, x0, dom = default_procurement_metric(problem)
        pwa_models = build_procurement_pwa_models(problem, candidates)
        nl_models = build_procurement_nonlinear_models(problem, candidates)

        pwa_rob = solve_pwa_hinge_exact(pwa_models, x0, metric, domain=dom, epsilon=0.0)
        eps_rob = solve_pwa_hinge_exact(pwa_models, x0, metric, domain=dom, epsilon=epsilon_regret)
        sim_ub = search_feasible_upper_bound(
            nl_models, x0, metric, domain=dom, epsilon=epsilon_regret, seed=observable_state.seed
        )
        sim_heur = compute_local_heuristic_radius(
            nl_models, x0, metric, domain=dom, epsilon=epsilon_regret
        )
        regret_metrics = compute_regret_metrics(
            pwa_models,
            x0,
            metric,
            domain=dom,
            epsilon=epsilon_regret,
            num_samples=250,
            seed=observable_state.seed,
        )

        selected_plan = next(
            (p for p in feasible_plans if p.plan_id == pwa_rob.selected_action_id),
            feasible_plans[0] if feasible_plans else None,
        )
        exposure = selected_plan.deterministic_cost if selected_plan is not None else 0.0
        is_switch_or_late = selected_plan is not None and (
            "SWITCH" in selected_plan.action_type or selected_plan.expected_delay_days > 0.0
        )
        imputed_fields = (
            ("incumbent_lead_time",)
            if disruption.uncertainty.is_imputed or completeness_score < 0.85
            else ()
        )
        state_report = StateCompletenessReport(
            completeness_score=completeness_score,
            imputed_parameters=imputed_fields,
            uncertain_parameters=("incumbent_lead_time",),
            is_stale=False,
            solver_suboptimal=(
                milp_result.optimality_status == OptimalityStatus.TIME_LIMIT_TERMINATED
            ),
            rbac_authorized=True,
            financial_exposure=exposure,
            involves_consequential_write=(
                observable_state.operating_mode == OperatingMode.SAP_LIVE
            ),
            involves_supplier_switch_or_sla_breach=is_switch_or_late,
        )
        policy_decision = evaluate_selective_policy(
            eps_rob,
            parameter_names=metric.parameter_names,
            state_report=state_report,
            regret=regret_metrics,
            thresholds=self._thresholds,
            operating_mode=observable_state.operating_mode,
        )

        trail.record(
            event_type="ROBUSTNESS_VERIFIED",
            actor=AgentRole.VERIFICATION_SPECIALIST.value,
            operating_mode=observable_state.operating_mode,
            entity_type="ProcurementProblem",
            entity_id=problem.instance_id,
            payload={
                "selected_action_id": pwa_rob.selected_action_id,
                "radius_exact": pwa_rob.radius if math.isfinite(pwa_rob.radius) else "INF",
                "radius_epsilon": eps_rob.radius if math.isfinite(eps_rob.radius) else "INF",
                "certificate_type": pwa_rob.certificate_type.value,
                "verdict": policy_decision.verdict.value,
                "cvar_95_regret": regret_metrics.cvar_95_regret,
            },
            timestamp=current_ts,
        )
        _add_trace(
            AgentRole.VERIFICATION_SPECIALIST,
            "verify_decision_robustness",
            f"Verified radius={pwa_rob.radius:.4f}, verdict={policy_decision.verdict.value}",
            {
                "exact_radius": pwa_rob.radius if math.isfinite(pwa_rob.radius) else 1e12,
                "epsilon_radius": eps_rob.radius if math.isfinite(eps_rob.radius) else 1e12,
                "cvar_95_regret": regret_metrics.cvar_95_regret,
                "verdict": policy_decision.verdict.value,
            },
        )

        # Role 7: GovernanceSpecialist
        decision_id = f"DEC-{disruption.id}"
        domain_actions = tuple(
            plan_to_business_action(
                p,
                material_id=problem.material_id,
                source_type=(
                    SourceSystemType.SYNTHETIC_TWIN
                    if observable_state.operating_mode == OperatingMode.SYNTHETIC_TWIN
                    else SourceSystemType.SAP_LIVE
                ),
            )
            for p in candidates
        )
        domain_cert = pwa_rob.to_domain_certificate(
            certificate_id=f"CERT-{disruption.id}",
            decision_id=decision_id,
            metric=metric,
            epsilon_result=eps_rob,
        )
        decision = Decision(
            id=decision_id,
            disruption_id=disruption.id,
            operating_mode=observable_state.operating_mode,
            selected_action_id=(selected_plan.plan_id if selected_plan is not None else None),
            candidate_actions=domain_actions,
            optimal_cost=(
                MoneyAmount(amount=selected_plan.deterministic_cost, currency="USD")
                if selected_plan is not None
                else None
            ),
            optimality_status=milp_result.optimality_status.value,
            verification_verdict=policy_decision.verdict,
            robustness_certificate=domain_cert,
            explanation_trace_ids=tuple(t.trace_id for t in traces),
            created_at=current_ts,
            provenance=SourceProvenance(
                source_type=(
                    SourceSystemType.SYNTHETIC_TWIN
                    if observable_state.operating_mode == OperatingMode.SYNTHETIC_TWIN
                    else SourceSystemType.SAP_LIVE
                ),
                system_id="veritas-orchestrator",
                endpoint="workflow://8-role-pipeline",
                is_simulated=(observable_state.operating_mode == OperatingMode.SYNTHETIC_TWIN),
            ),
        )

        approval_req: ApprovalRequest | None = None
        if (
            selected_plan is not None
            and policy_decision.verdict != VerificationVerdict.ABSTAIN
            and self._rbac.has_permission(actor, Permission.REQUEST_APPROVAL)
        ):
            approval_req = self._governance.create_approval_request(
                decision,
                requester=actor,
                rationale=(
                    f"Action {selected_plan.plan_id} (${selected_plan.deterministic_cost:,.2f}), "
                    f"verdict={policy_decision.verdict.value}, "
                    f"certificate={domain_cert.certificate_type.value}"
                ),
                audit_trail=trail,
                now=current_ts,
            )

        _add_trace(
            AgentRole.GOVERNANCE_SPECIALIST,
            "evaluate_governance_gate",
            f"Decision {decision_id} gated with verdict={policy_decision.verdict.value}",
            {
                "decision_id": decision_id,
                "approval_required": approval_req is not None,
                "financial_exposure": exposure,
            },
        )

        # Role 8: ExplanationSpecialist
        explanation = await generate_grounded_explanation(
            decision,
            traces,
            robustness=pwa_rob,
            sim_metrics=sim_metrics,
            llm_client=self._llm_client,
        )
        trail.record(
            event_type="EXPLANATION_GENERATED",
            actor=AgentRole.EXPLANATION_SPECIALIST.value,
            operating_mode=observable_state.operating_mode,
            entity_type="Decision",
            entity_id=decision.id,
            payload={
                "referenced_trace_ids": list(explanation.referenced_trace_ids),
                "used_llm": explanation.used_llm,
                "certificate_type": CertificateType.EXACT.value,
            },
            timestamp=current_ts,
        )
        _add_trace(
            AgentRole.EXPLANATION_SPECIALIST,
            "generate_grounded_explanation",
            "Produced trace-grounded executive and counterfactual explanation",
            {
                "citations_count": len(explanation.citations),
                "used_llm": explanation.used_llm,
            },
        )

        return AgentWorkflowState(
            workflow_id=f"WF-{disruption.id}",
            operating_mode=observable_state.operating_mode,
            seed=observable_state.seed,
            step_count=step,
            max_steps=max_steps,
            disruption=disruption,
            propagation=propagation,
            problem=problem,
            candidate_plans=candidates,
            feasible_plans=feasible_plans,
            rejected_plans=rejected_plans,
            milp_result=milp_result,
            oracle_result=oracle_result,
            simulation_metrics=sim_metrics,
            pwa_robustness=pwa_rob,
            sim_upper_bound=sim_ub,
            sim_heuristic=sim_heur,
            epsilon_robustness=eps_rob,
            regret_metrics=regret_metrics,
            policy_decision=policy_decision,
            decision=decision,
            approval_request=approval_req,
            explanation=explanation,
            trace_entries=tuple(traces),
            audit_events_count=len(trail.events),
        )

    async def execute_approved_decision(
        self,
        workflow: AgentWorkflowState,
        *,
        provider: ERPDataProvider,
        approver: ActorContext,
        executor: ActorContext,
        idempotency_key: str,
        approved: bool = True,
        approval_note: str = "Approved via VeritasERP governance gate",
        allow_live_writes: bool = False,
        audit_trail: AuditTrailManager | None = None,
        now: datetime | None = None,
    ) -> tuple[ApprovalRequest, ExecutionOutcome | None]:
        """Resolve human approval and execute approved action via GovernanceService."""
        if workflow.approval_request is None or workflow.decision.selected_action_id is None:
            raise GovernanceViolationError("Workflow has no pending approval or selected action")

        selected_action: BusinessAction = next(
            a
            for a in workflow.decision.candidate_actions
            if a.id == workflow.decision.selected_action_id
        )
        if selected_action.feasibility_status == FeasibilityStatus.INFEASIBLE:
            raise GovernanceViolationError("Cannot execute an infeasible BusinessAction")

        resolved = self._governance.resolve_approval_request(
            workflow.approval_request,
            approver=approver,
            operating_mode=provider.operating_mode,
            approved=approved,
            note=approval_note,
            audit_trail=audit_trail,
            now=now,
        )
        if not approved:
            return resolved, None

        outcome = await self._governance.authorize_and_execute(
            provider,
            selected_action,
            actor=executor,
            approval=resolved,
            idempotency_key=idempotency_key,
            dry_run=False,
            allow_live_writes=allow_live_writes,
            audit_trail=audit_trail,
            now=now,
        )
        return resolved, outcome

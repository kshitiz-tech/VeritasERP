"""In-memory workspace session managing the active workflow, approvals, and audit chain."""

import asyncio
import math
from datetime import timedelta
from pathlib import Path

import numpy as np
from scripts.run_prototype import build_prot_001_twin

from backend.agents import (
    AgentWorkflowState,
    VeritasWorkflowOrchestrator,
    parse_untrusted_disruption_alert,
)
from backend.api.schemas import (
    ApprovalsStateResponse,
    AuditExplorerResponse,
    BenchmarksResponse,
    DisruptionInvestigationResponse,
    GraphEdgeView,
    GraphImpactResponse,
    GraphNodeView,
    InteractivePerturbationRequest,
    InteractivePerturbationResponse,
    OverviewResponse,
    PerturbedActionEvaluation,
    ResolveApprovalRequest,
    RobustnessLabResponse,
    RunTelemetry,
    ScenarioRunRequest,
    SensitivityPoint,
    SliderBound,
    StrategyComparisonResponse,
)
from backend.core.config import Settings, get_settings
from backend.core.exceptions import GovernanceViolationError
from backend.domain.common import (
    OperatingMode,
    SourceProvenance,
    SourceSystemType,
    UncertaintyMetadata,
    utc_now,
)
from backend.domain.decisions import ApprovalRequest, DisruptionEvent
from backend.governance import (
    ActorContext,
    AuditTrailManager,
    ExecutionOutcome,
    GovernanceService,
    UserRole,
)
from backend.graph import EnterpriseGraphAnalyzer, EnterpriseKnowledgeGraph
from backend.integrations.sap.process_mining_summary import (
    ProcessMiningSummary,
    load_process_mining_summary,
)
from backend.integrations.sap.synthetic_provider import SyntheticERPProvider
from backend.optimization import evaluate_allocation_plan
from backend.robustness import (
    build_procurement_pwa_models,
    default_procurement_metric,
    solve_pwa_hinge_exact,
)
from backend.simulation.digital_twin import (
    ObservableERPState,
    generate_synthetic_twin,
    load_twin_config,
)


class WorkspaceSession:
    """Thread-safe workspace controller backing the 8 VeritasERP API routes."""

    def __init__(self, *, settings: Settings | None = None) -> None:
        self._settings = settings or get_settings()
        self._lock = asyncio.Lock()
        self._audit_trail = AuditTrailManager()
        self._governance = GovernanceService()
        self._orchestrator = VeritasWorkflowOrchestrator(governance=self._governance)

        self._scenario_id: str = "PROT-001"
        self._observable: ObservableERPState | None = None
        self._workflow: AgentWorkflowState | None = None
        self._injection_signals: tuple[str, ...] = ()
        self._approvals: list[ApprovalRequest] = []
        self._outcomes: list[ExecutionOutcome] = []
        self._pm_summary: ProcessMiningSummary | None = self._load_default_pm_summary()

    @staticmethod
    def _load_default_pm_summary() -> ProcessMiningSummary | None:
        path = Path("datasets/metadata/bpi2019_summary.json")
        if path.exists():
            return load_process_mining_summary(path)
        return None

    async def ensure_initialized(self) -> AgentWorkflowState:
        """Lazily initialize the workspace with deterministic PROT-001 (seed=42)."""
        if self._workflow is None:
            await self.run_scenario(ScenarioRunRequest())
        assert self._workflow is not None
        return self._workflow

    async def run_scenario(self, req: ScenarioRunRequest) -> AgentWorkflowState:
        """Execute (or re-run) a deterministic scenario and optionally parse an untrusted alert."""
        async with self._lock:
            if req.scenario_type == "prot_001":
                twin = build_prot_001_twin(seed=req.seed)
                scenario_label = "PROT-001"
            else:
                twin = generate_synthetic_twin(load_twin_config(req.scenario_type), seed=req.seed)
                scenario_label = req.scenario_type.upper()

            obs = twin.observable_state
            disruption = obs.disruption_events[0]
            signals: tuple[str, ...] = ()

            if req.custom_alert_text and req.custom_alert_text.strip():
                known_entities: dict[str, tuple[str, ...]] = {
                    "PurchaseOrder": tuple(po.id for po in obs.purchase_orders),
                    "Supplier": tuple(s.id for s in obs.suppliers),
                    "Material": tuple(m.id for m in obs.materials),
                }
                proposal = await parse_untrusted_disruption_alert(
                    req.custom_alert_text,
                    known_entities=known_entities,
                )
                signals = proposal.injection_signals_detected
                disruption = DisruptionEvent(
                    id=f"DISR-CUSTOM-{req.seed}",
                    disruption_type=proposal.disruption_type,
                    severity=proposal.severity,
                    affected_entity_type=proposal.affected_entity_type,
                    affected_entity_id=proposal.affected_entity_id,
                    estimated_delay_days=proposal.estimated_delay_days,
                    description=proposal.sanitized_description,
                    reported_at=obs.generated_at,
                    is_untrusted_text=True,
                    provenance=SourceProvenance(
                        source_type=SourceSystemType.SYNTHETIC_TWIN,
                        system_id="api-alert-parser",
                        endpoint="api://v1/scenarios/run",
                        retrieved_at=obs.generated_at,
                        is_simulated=True,
                    ),
                    uncertainty=UncertaintyMetadata(
                        std_error=2.5,
                        lower_95=max(0.0, round(proposal.estimated_delay_days - 4.9, 2)),
                        upper_95=round(proposal.estimated_delay_days + 4.9, 2),
                        completeness_score=0.90,
                        is_imputed=bool(signals),
                    ),
                )

            analyst = ActorContext(
                actor_id="api-analyst",
                role=UserRole.ANALYST,
                allowed_operating_modes=(OperatingMode.SYNTHETIC_TWIN,),
            )
            trail = AuditTrailManager()
            governance = GovernanceService()
            orchestrator = VeritasWorkflowOrchestrator(governance=governance)

            wf = await orchestrator.run(
                obs,
                disruption,
                actor=analyst,
                audit_trail=trail,
                sim_replications=req.sim_replications,
                epsilon_regret=req.epsilon_regret,
                now=utc_now(),
            )
            self._scenario_id = scenario_label
            self._observable = obs
            self._workflow = wf
            self._injection_signals = signals
            self._audit_trail = trail
            self._governance = governance
            self._orchestrator = orchestrator
            self._approvals = [wf.approval_request] if wf.approval_request is not None else []
            self._outcomes = []
            return wf

    async def get_overview(self) -> OverviewResponse:
        wf = await self.ensure_initialized()
        assert self._observable is not None
        provider = SyntheticERPProvider(self._observable)
        chain_check = AuditTrailManager.verify_chain(self._audit_trail.events)
        counts = {
            "suppliers": len(self._observable.suppliers),
            "materials": len(self._observable.materials),
            "warehouses": len(self._observable.warehouses),
            "purchase_orders": len(self._observable.purchase_orders),
            "production_orders": len(self._observable.production_orders),
            "sales_orders": len(self._observable.sales_orders),
            "customers": len(self._observable.customers),
        }
        return OverviewResponse(
            operating_mode=wf.operating_mode,
            scenario_id=self._scenario_id,
            seed=wf.seed,
            provider_capabilities=provider.capabilities,
            entity_counts=counts,
            active_disruption=wf.disruption,
            selected_action_id=wf.decision.selected_action_id,
            optimal_cost_amount=(
                wf.decision.optimal_cost.amount if wf.decision.optimal_cost else None
            ),
            optimal_cost_currency=(
                wf.decision.optimal_cost.currency if wf.decision.optimal_cost else "USD"
            ),
            verification_verdict=wf.policy_decision.verdict,
            pwa_exact_radius=(
                wf.pwa_robustness.radius if math.isfinite(wf.pwa_robustness.radius) else 1e12
            ),
            is_infinite_radius=wf.pwa_robustness.is_infinite_radius,
            audit_event_count=chain_check.total_events,
            audit_chain_valid=chain_check.is_valid,
            process_mining_summary=self._pm_summary,
        )

    async def get_disruption(self) -> DisruptionInvestigationResponse:
        wf = await self.ensure_initialized()
        return DisruptionInvestigationResponse(
            operating_mode=wf.operating_mode,
            scenario_id=self._scenario_id,
            disruption=wf.disruption,
            injection_signals_detected=self._injection_signals,
            completeness_score=wf.disruption.uncertainty.completeness_score,
            trace_entries=wf.trace_entries,
            explanation=wf.explanation,
        )

    async def get_graph_impact(self) -> GraphImpactResponse:
        wf = await self.ensure_initialized()
        assert self._observable is not None
        kg = EnterpriseKnowledgeGraph.from_observable_state(self._observable)
        analyzer = EnterpriseGraphAnalyzer(kg)

        impacted_by_id = {n.node_id: n for n in wf.propagation.impacted_nodes}
        nodes: list[GraphNodeView] = []
        for nid in wf.propagation.subgraph_nodes:
            attrs = kg.node_attrs(nid)
            imp = impacted_by_id.get(nid)
            nodes.append(
                GraphNodeView(
                    node_id=nid,
                    entity_id=str(attrs["entity_id"]),
                    node_type=attrs["node_type"],
                    hop_distance=imp.hop_distance if imp else None,
                    propagated_delay_days=imp.propagated_delay_days if imp else 0.0,
                    slack_days=imp.slack_days if imp else None,
                    importance_score=imp.importance_score if imp else 0.0,
                    is_on_critical_path=imp.is_on_critical_path if imp else False,
                    is_source=(nid == wf.propagation.source_node_id),
                )
            )
        edges = tuple(
            GraphEdgeView(source=u, target=v, edge_type=et)
            for u, v, et in wf.propagation.subgraph_edges
        )
        inc_sup_id = wf.problem.suppliers[0].supplier_id
        alt_sups = analyzer.query_alternative_suppliers(
            wf.problem.material_id, exclude_supplier_id=inc_sup_id
        )
        sub_inv = analyzer.query_substitute_inventory(wf.problem.material_id)
        return GraphImpactResponse(
            operating_mode=wf.operating_mode,
            propagation=wf.propagation,
            nodes=tuple(nodes),
            edges=edges,
            alternative_suppliers=alt_sups,
            substitute_inventory=sub_inv,
        )

    async def get_strategies(self) -> StrategyComparisonResponse:
        wf = await self.ensure_initialized()
        return StrategyComparisonResponse(
            operating_mode=wf.operating_mode,
            problem=wf.problem,
            candidate_plans=wf.candidate_plans,
            feasible_plans=wf.feasible_plans,
            rejected_plans=wf.rejected_plans,
            milp_result=wf.milp_result,
            oracle_result=wf.oracle_result,
            simulation_metrics=wf.simulation_metrics,
        )

    async def get_robustness(self) -> RobustnessLabResponse:
        wf = await self.ensure_initialized()
        metric, x0, dom = default_procurement_metric(wf.problem)
        slider_bounds = (
            SliderBound(
                parameter_name="incumbent_lead_time",
                unit="days",
                nominal_value=round(float(x0[0]), 4),
                scale=metric.scales[0],
                min_delta=round(float(dom.lower_bounds[0] or -10.0), 4),
                max_delta=round(float(dom.upper_bounds[0] or 20.0), 4),
                step=0.25,
            ),
            SliderBound(
                parameter_name="backup_unit_price",
                unit="USD/unit",
                nominal_value=round(float(x0[1]), 4),
                scale=metric.scales[1],
                min_delta=round(max(-30.0, float(dom.lower_bounds[1] or -30.0)), 4),
                max_delta=round(min(60.0, float(dom.upper_bounds[1] or 60.0)), 4),
                step=1.0,
            ),
        )

        pwa_models = build_procurement_pwa_models(wf.problem, wf.candidate_plans)
        sweep_deltas = np.linspace(
            max(-8.0, float(dom.lower_bounds[0] or -8.0)),
            min(16.0, float(dom.upper_bounds[0] or 16.0)),
            17,
        )
        sweep: list[SensitivityPoint] = []
        for d_lt in sweep_deltas:
            xp = np.array([float(x0[0]) + float(d_lt), float(x0[1])], dtype=np.float64)
            sweep.append(
                SensitivityPoint(
                    delta_lead_time_days=round(float(d_lt), 3),
                    costs_by_plan_id={
                        m.action_id: round(m.evaluate_cost(xp), 2) for m in pwa_models
                    },
                    feasible_by_plan_id={m.action_id: m.is_feasible(xp) for m in pwa_models},
                )
            )

        return RobustnessLabResponse(
            operating_mode=wf.operating_mode,
            parameter_names=metric.parameter_names,
            units_map=metric.units_map,
            slider_bounds=slider_bounds,
            pwa_exact=wf.pwa_robustness,
            epsilon_exact=wf.epsilon_robustness,
            sim_upper_bound=wf.sim_upper_bound,
            sim_heuristic=wf.sim_heuristic,
            regret_metrics=wf.regret_metrics,
            policy_decision=wf.policy_decision,
            sensitivity_sweep=tuple(sweep),
        )

    async def perturb_robustness(
        self, req: InteractivePerturbationRequest
    ) -> InteractivePerturbationResponse:
        wf = await self.ensure_initialized()
        metric, x0, dom = default_procurement_metric(wf.problem, norm_type=req.norm_type)
        pwa_models = build_procurement_pwa_models(wf.problem, wf.candidate_plans)

        exact_res = solve_pwa_hinge_exact(pwa_models, x0, metric, domain=dom, epsilon=0.0)
        eps_res = solve_pwa_hinge_exact(
            pwa_models, x0, metric, domain=dom, epsilon=req.epsilon_regret
        )

        delta_vec = np.array(
            [req.delta_incumbent_lead_time_days, req.delta_backup_unit_price_usd],
            dtype=np.float64,
        )
        std_radius = metric.norm(delta_vec)
        xp = x0 + delta_vec

        # Evaluate directly against deterministic Phase 3 evaluator for total consistency
        incumbent = next(
            (s for s in wf.problem.suppliers if s.is_incumbent), wf.problem.suppliers[0]
        )
        backups = [
            s
            for s in wf.problem.suppliers
            if s.supplier_id != incumbent.supplier_id and s.is_eligible
        ]
        backup = backups[0] if backups else incumbent
        new_sups = []
        for s in wf.problem.suppliers:
            upd: dict[str, float] = {}
            if s.supplier_id == incumbent.supplier_id:
                lt_new = max(0.0, float(xp[0]))
                upd["normal_lead_time_days"] = lt_new
                upd["expedited_lead_time_days"] = min(s.expedited_lead_time_days, lt_new)
            if s.supplier_id == backup.supplier_id:
                upd["unit_price"] = max(0.0, float(xp[1]))
            new_sups.append(s.model_copy(update=upd) if upd else s)
        pert_problem = wf.problem.model_copy(update={"suppliers": tuple(new_sups)})

        evals: list[PerturbedActionEvaluation] = []
        feasible_evals: list[PerturbedActionEvaluation] = []
        for plan in wf.candidate_plans:
            ev = evaluate_allocation_plan(
                pert_problem,
                plan_id=plan.plan_id,
                action_type=plan.action_type,
                title=plan.title,
                order_quantities_normal=plan.order_quantities_normal,
                order_quantities_expedited=plan.order_quantities_expedited,
                transfer_quantities=plan.transfer_quantities,
            )
            is_f = ev.feasibility_status.value == "FEASIBLE"
            item = PerturbedActionEvaluation(
                plan_id=ev.plan_id,
                action_type=ev.action_type,
                perturbed_cost=ev.deterministic_cost,
                is_feasible=is_f,
                violated_constraints=ev.violated_constraints,
            )
            evals.append(item)
            if is_f:
                feasible_evals.append(item)

        nom_winner_id = exact_res.selected_action_id
        if feasible_evals:
            best_pert = min(feasible_evals, key=lambda item: (item.perturbed_cost, item.plan_id))
            pert_winner_id: str | None = best_pert.plan_id
        else:
            pert_winner_id = None

        nom_eval = next((e for e in evals if e.plan_id == nom_winner_id), None)
        nom_feas = nom_eval.is_feasible if nom_eval is not None else False
        if not nom_feas or pert_winner_id is None:
            realized_regret = 1e6
        else:
            best_cost = min(e.perturbed_cost for e in feasible_evals)
            assert nom_eval is not None
            realized_regret = max(0.0, nom_eval.perturbed_cost - best_cost)

        r_exact = exact_res.radius if math.isfinite(exact_res.radius) else 1e12
        r_eps = eps_res.radius if math.isfinite(eps_res.radius) else 1e12
        return InteractivePerturbationResponse(
            norm_type=req.norm_type,
            standardized_radius=round(std_radius, 6),
            exact_radius=round(r_exact, 6),
            epsilon_radius=round(r_eps, 6),
            is_infinite_exact_radius=exact_res.is_infinite_radius,
            is_infinite_epsilon_radius=eps_res.is_infinite_radius,
            within_exact_ball=(std_radius < exact_res.radius - 1e-8),
            within_epsilon_ball=(std_radius < eps_res.radius - 1e-8),
            nominal_winner_id=nom_winner_id,
            perturbed_winner_id=pert_winner_id,
            decision_flipped=(pert_winner_id != nom_winner_id),
            nominal_winner_feasible_at_perturbed=nom_feas,
            realized_regret=round(realized_regret, 4),
            regret_exceeds_epsilon=(not nom_feas or realized_regret > req.epsilon_regret + 1e-6),
            parameter_contributions=metric.parameter_attribution(delta_vec),
            action_evaluations=tuple(evals),
        )

    async def get_approvals(self) -> ApprovalsStateResponse:
        wf = await self.ensure_initialized()
        selected_action = next(
            (a for a in wf.decision.candidate_actions if a.id == wf.decision.selected_action_id),
            None,
        )
        return ApprovalsStateResponse(
            operating_mode=wf.operating_mode,
            veritas_allow_sap_writes=self._settings.veritas_allow_sap_writes,
            selected_action=selected_action,
            approvals=tuple(self._approvals),
            execution_outcomes=tuple(self._outcomes),
        )

    async def resolve_approval(
        self, approval_id: str, req: ResolveApprovalRequest
    ) -> ApprovalsStateResponse:
        async with self._lock:
            wf = await self.ensure_initialized()
            assert self._observable is not None
            idx = next((i for i, a in enumerate(self._approvals) if a.id == approval_id), None)
            if idx is None:
                raise GovernanceViolationError(f"ApprovalRequest '{approval_id}' not found")

            target_req = self._approvals[idx]
            approver = ActorContext(
                actor_id=req.approver_id,
                role=req.approver_role,
                allowed_operating_modes=(wf.operating_mode,),
                max_approval_exposure=500_000.0,
            )
            now_ts = utc_now()
            resolved = self._governance.resolve_approval_request(
                target_req,
                approver=approver,
                operating_mode=wf.operating_mode,
                approved=req.approved,
                note=req.note,
                audit_trail=self._audit_trail,
                now=now_ts,
            )
            self._approvals[idx] = resolved

            if req.approved and req.execute_if_approved and wf.decision.selected_action_id:
                action = next(
                    a
                    for a in wf.decision.candidate_actions
                    if a.id == wf.decision.selected_action_id
                )
                idemp = req.idempotency_key.strip() or f"IDEMP-{approval_id}-{wf.seed}"
                provider = SyntheticERPProvider(self._observable)
                outcome = await self._governance.authorize_and_execute(
                    provider,
                    action,
                    actor=approver,
                    approval=resolved,
                    idempotency_key=idemp,
                    dry_run=False,
                    allow_live_writes=self._settings.veritas_allow_sap_writes,
                    audit_trail=self._audit_trail,
                    now=now_ts + timedelta(seconds=1),
                )
                if not any(o.idempotency_key == outcome.idempotency_key for o in self._outcomes):
                    self._outcomes.append(outcome)

            return await self.get_approvals()

    async def get_audit(self) -> AuditExplorerResponse:
        wf = await self.ensure_initialized()
        events = self._audit_trail.events
        verification = AuditTrailManager.verify_chain(events)
        return AuditExplorerResponse(
            operating_mode=wf.operating_mode,
            events=events,
            verification=verification,
        )

    async def get_benchmarks(self) -> BenchmarksResponse:
        wf = await self.ensure_initialized()
        chain_check = AuditTrailManager.verify_chain(self._audit_trail.events)
        sim_reps = wf.simulation_metrics[0].num_replications if wf.simulation_metrics else 0
        crn = wf.simulation_metrics[0].use_common_random_numbers if wf.simulation_metrics else False
        telemetry = RunTelemetry(
            scenario_id=self._scenario_id,
            seed=wf.seed,
            milp_solve_time_seconds=wf.milp_result.solve_time_seconds,
            oracle_solve_time_seconds=(
                wf.oracle_result.solve_time_seconds if wf.oracle_result else None
            ),
            optimality_gap=wf.milp_result.optimality_gap,
            sim_replications=sim_reps,
            crn_enabled=crn,
            pwa_exact_radius=(
                wf.pwa_robustness.radius if math.isfinite(wf.pwa_robustness.radius) else 1e12
            ),
            epsilon_regret_radius=(
                wf.epsilon_robustness.radius
                if wf.epsilon_robustness and math.isfinite(wf.epsilon_robustness.radius)
                else None
            ),
            audit_chain_valid=chain_check.is_valid,
        )
        return BenchmarksResponse(
            operating_mode=wf.operating_mode,
            process_mining_summary=self._pm_summary,
            latest_run_telemetry=telemetry,
        )

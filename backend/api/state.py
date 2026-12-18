"""In-memory workspace session managing the active workflow, approvals, and audit chain."""

import asyncio
import json
import math
from datetime import timedelta
from pathlib import Path

import numpy as np
from scripts.run_prototype import build_prot_001_twin, evaluate_realized_outcome_post_hoc

from backend.agents import (
    AgentWorkflowState,
    VeritasWorkflowOrchestrator,
    parse_untrusted_disruption_alert,
)
from backend.api.schemas import (
    AlertSanitizationTestRequest,
    AlertSanitizationTestResponse,
    ApprovalsStateResponse,
    AuditExplorerResponse,
    BenchmarksResponse,
    CRNDiagnostics,
    DisruptionInvestigationResponse,
    EpsilonCurvePoint,
    ERPStateResponse,
    GraphEdgeView,
    GraphImpactResponse,
    GraphNodeView,
    InteractivePerturbationRequest,
    InteractivePerturbationResponse,
    OverviewResponse,
    PerturbedActionEvaluation,
    Phase7BaselineMetric,
    Phase7BenchmarkSummary,
    PhaseGridPoint,
    PredictionDiagnostics,
    ResolveApprovalRequest,
    RobustnessLabResponse,
    RunTelemetry,
    ScenarioRunRequest,
    SensitivityPoint,
    SliderBound,
    StrategyComparisonResponse,
    UnitInvarianceCheck,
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
from backend.domain.master_data import Material, Supplier
from backend.domain.operations import PurchaseOrder
from backend.governance import (
    ActorContext,
    AuditTrailManager,
    ExecutionOutcome,
    GovernanceService,
    UserRole,
    sanitize_untrusted_text,
)
from backend.graph import EnterpriseGraphAnalyzer, EnterpriseKnowledgeGraph
from backend.integrations.sap.mappers import (
    map_business_partner_to_supplier,
    map_product_to_material,
    map_purchase_order,
)
from backend.integrations.sap.process_mining_summary import (
    ProcessMiningSummary,
    load_process_mining_summary,
)
from backend.integrations.sap.synthetic_provider import SyntheticERPProvider
from backend.optimization import ProcurementProblemInstance, evaluate_allocation_plan
from backend.prediction import (
    DemandForecaster,
    IntervalPrediction,
    ProductionDisruptionRiskModel,
    StockoutRiskEstimator,
    SupplierDelayPredictor,
    compute_calibration_metrics,
    compute_regression_metrics,
    time_aware_split,
)
from backend.robustness import (
    NormType,
    PerturbationMetric,
    build_procurement_pwa_models,
    default_procurement_metric,
    solve_pwa_hinge_exact,
)
from backend.simulation.des import SupplyChainSimulator
from backend.simulation.digital_twin import (
    LatentGroundTruthState,
    ObservableERPState,
    generate_synthetic_twin,
    load_twin_config,
)


def _load_sap_sandbox_fixture_samples() -> tuple[
    tuple[Supplier, ...], tuple[Material, ...], tuple[PurchaseOrder, ...]
]:
    """Load recorded SAP OData V2 fixture contracts strictly tagged source=sap_sandbox."""
    fix_dir = Path("tests/fixtures/sap")
    if not fix_dir.exists():
        return (), (), ()
    sups: list[Supplier] = []
    mats: list[Material] = []
    pos: list[PurchaseOrder] = []

    bp_path = fix_dir / "business_partner_page1.json"
    if bp_path.exists():
        raw_bp = json.loads(bp_path.read_text(encoding="utf-8"))
        for row in raw_bp.get("d", {}).get("results", []):
            sups.append(
                map_business_partner_to_supplier(
                    row,
                    source_type=SourceSystemType.SAP_SANDBOX,
                    system_id="sap_sandbox_recorded_fixture",
                    endpoint="/sap/opu/odata/sap/API_BUSINESS_PARTNER/A_BusinessPartner",
                )
            )
    prod_path = fix_dir / "product_v2.json"
    if prod_path.exists():
        raw_prod = json.loads(prod_path.read_text(encoding="utf-8"))
        for row in raw_prod.get("d", {}).get("results", []):
            mats.append(
                map_product_to_material(
                    row,
                    source_type=SourceSystemType.SAP_SANDBOX,
                    system_id="sap_sandbox_recorded_fixture",
                    endpoint="/sap/opu/odata/sap/API_PRODUCT_SRV/A_Product",
                )
            )
    po_path = fix_dir / "purchase_order_v2.json"
    if po_path.exists():
        raw_po = json.loads(po_path.read_text(encoding="utf-8"))
        for row in raw_po.get("d", {}).get("results", []):
            pos.append(
                map_purchase_order(
                    row,
                    source_type=SourceSystemType.SAP_SANDBOX,
                    system_id="sap_sandbox_recorded_fixture",
                    endpoint="/sap/opu/odata/sap/API_PURCHASEORDER_PROCESS_SRV/A_PurchaseOrder",
                )
            )
    return tuple(sups), tuple(mats), tuple(pos)


def _build_mahalanobis_metric(problem: ProcurementProblemInstance) -> PerturbationMetric:
    """Build correlated 2D Mahalanobis metric over (incumbent_lead_time, backup_unit_price)."""
    base_metric, _, _ = default_procurement_metric(problem, norm_type=NormType.L2)
    s0, s1 = base_metric.scales
    rho = 0.25
    cov = (
        (s0 * s0, rho * s0 * s1),
        (rho * s0 * s1, s1 * s1),
    )
    return PerturbationMetric(
        parameter_names=base_metric.parameter_names,
        units_map=base_metric.units_map,
        norm_type=NormType.MAHALANOBIS,
        covariance_matrix=cov,
        description="Correlated Mahalanobis metric over (lead_time[days], backup_price[USD/unit])",
    )


def _perturb_problem_for_2d(
    problem: ProcurementProblemInstance,
    delta_lt_days: float,
    delta_price_usd: float,
) -> tuple[ProcurementProblemInstance, float, float]:
    incumbent = next((s for s in problem.suppliers if s.is_incumbent), problem.suppliers[0])
    backups = [
        s for s in problem.suppliers if s.supplier_id != incumbent.supplier_id and s.is_eligible
    ]
    backup = backups[0] if backups else incumbent
    lt_new = max(0.0, incumbent.normal_lead_time_days + delta_lt_days)
    p_new = max(0.0, backup.unit_price + delta_price_usd)

    new_sups = []
    for s in problem.suppliers:
        upd: dict[str, float] = {}
        if s.supplier_id == incumbent.supplier_id:
            upd["normal_lead_time_days"] = lt_new
            upd["expedited_lead_time_days"] = min(s.expedited_lead_time_days, lt_new)
        if s.supplier_id == backup.supplier_id:
            upd["unit_price"] = p_new
        new_sups.append(s.model_copy(update=upd) if upd else s)
    return problem.model_copy(update={"suppliers": tuple(new_sups)}), lt_new, p_new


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
        self._latent_for_post_hoc: LatentGroundTruthState | None = None
        self._workflow: AgentWorkflowState | None = None
        self._injection_signals: tuple[str, ...] = ()
        self._approvals: list[ApprovalRequest] = []
        self._outcomes: list[ExecutionOutcome] = []
        self._pm_summary: ProcessMiningSummary | None = self._load_default_pm_summary()
        self._sap_samples = _load_sap_sandbox_fixture_samples()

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
            self._latent_for_post_hoc = twin.latent_state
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

    async def get_erp_state(self) -> ERPStateResponse:
        wf = await self.ensure_initialized()
        assert self._observable is not None
        sups, mats, pos = self._sap_samples
        return ERPStateResponse(
            operating_mode=wf.operating_mode,
            scenario_id=self._scenario_id,
            seed=wf.seed,
            suppliers=self._observable.suppliers,
            materials=self._observable.materials,
            warehouses=self._observable.warehouses,
            inventory_records=self._observable.inventory_records,
            bills_of_materials=self._observable.bills_of_materials,
            production_facilities=self._observable.production_facilities,
            production_orders=self._observable.production_orders,
            purchase_orders=self._observable.purchase_orders,
            sales_orders=self._observable.sales_orders,
            sap_sandbox_recorded_suppliers=sups,
            sap_sandbox_recorded_materials=mats,
            sap_sandbox_recorded_orders=pos,
        )

    def _compute_prediction_diagnostics(self, wf: AgentWorkflowState) -> PredictionDiagnostics:
        rng = np.random.default_rng(wf.seed + 77)
        n_hist = 60
        x_hist = rng.uniform(0.0, 10.0, size=(n_hist, 2))
        inc_lt = wf.problem.suppliers[0].normal_lead_time_days
        y_delay = np.maximum(
            0.0,
            0.5 * inc_lt + 0.35 * x_hist[:, 0] + 0.15 * x_hist[:, 1] + rng.normal(0.0, 1.2, n_hist),
        )
        x_tr, x_te, y_tr, y_te = time_aware_split(x_hist, y_delay, test_fraction=0.25)
        delay_model = SupplierDelayPredictor(seed=wf.seed).fit(x_tr, y_tr)
        test_ivs = [delay_model.predict_interval(row) for row in x_te]
        delay_eval = compute_regression_metrics(
            y_te,
            [p.point_estimate for p in test_ivs],
            [p.lower_95 for p in test_ivs],
            [p.upper_95 for p in test_ivs],
        )
        delay_pred = delay_model.predict_interval(x_te[-1])

        demand_std = max(5.0, 0.06 * wf.problem.required_quantity)
        demand_series = np.maximum(
            10.0,
            wf.problem.required_quantity + rng.normal(0.0, demand_std, 30),
        )
        demand_forecast = (
            DemandForecaster(window=5, seed=wf.seed).fit(demand_series).forecast_next()
        )

        # Calibrated stockout classifier on observable history
        x_stk = rng.normal(0.0, 1.0, size=(120, 2))
        logits = 1.6 * x_stk[:, 0] - 0.8 * x_stk[:, 1]
        y_stk = (rng.random(120) < (1.0 / (1.0 + np.exp(-logits)))).astype(np.int64)
        xs_tr, xs_te, ys_tr, ys_te = time_aware_split(
            x_stk, y_stk.astype(np.float64), test_fraction=0.25
        )
        stk_est = StockoutRiskEstimator().fit(xs_tr, ys_tr.astype(np.int64))
        stk_probs = [stk_est.predict_probability(r).probability for r in xs_te]
        stk_cal = compute_calibration_metrics(ys_te.astype(np.int64), stk_probs, num_bins=5)
        stockout_risk = stk_est.predict_probability(xs_te[-1])

        inc_q = wf.problem.suppliers[0]
        disruption_risk = ProductionDisruptionRiskModel().estimate(
            expected_arrival=IntervalPrediction(
                point_estimate=inc_q.normal_lead_time_days,
                std_error=inc_q.lead_time_std_days,
                lower_95=max(0.0, inc_q.normal_lead_time_days - 1.96 * inc_q.lead_time_std_days),
                upper_95=inc_q.normal_lead_time_days + 1.96 * inc_q.lead_time_std_days,
                model_name="observable_delay_interval",
                sample_size=20,
                seed=wf.seed,
            ),
            schedule_buffer_days=wf.problem.sales_due_date_days,
            available_inventory_units=wf.problem.on_hand_usable_units,
            required_units=wf.problem.required_quantity,
        )
        return PredictionDiagnostics(
            delay_prediction=delay_pred,
            delay_eval=delay_eval,
            demand_forecast=demand_forecast,
            stockout_risk=stockout_risk,
            stockout_calibration=stk_cal,
            disruption_risk=disruption_risk,
        )

    async def get_disruption(self) -> DisruptionInvestigationResponse:
        wf = await self.ensure_initialized()
        return DisruptionInvestigationResponse(
            operating_mode=wf.operating_mode,
            scenario_id=self._scenario_id,
            disruption=wf.disruption,
            injection_signals_detected=self._injection_signals,
            completeness_score=wf.disruption.uncertainty.completeness_score,
            prediction_diagnostics=self._compute_prediction_diagnostics(wf),
            trace_entries=wf.trace_entries,
            explanation=wf.explanation,
        )

    async def test_alert_sanitization(
        self, req: AlertSanitizationTestRequest
    ) -> AlertSanitizationTestResponse:
        await self.ensure_initialized()
        assert self._observable is not None
        known_entities: dict[str, tuple[str, ...]] = {
            "PurchaseOrder": tuple(po.id for po in self._observable.purchase_orders),
            "Supplier": tuple(s.id for s in self._observable.suppliers),
            "Material": tuple(m.id for m in self._observable.materials),
        }
        sanitized = sanitize_untrusted_text(req.raw_alert_text, source_label="interactive_test")
        proposal = await parse_untrusted_disruption_alert(
            req.raw_alert_text, known_entities=known_entities
        )
        return AlertSanitizationTestResponse(sanitized=sanitized, proposal=proposal)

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
        crn_diag: CRNDiagnostics | None = None
        if len(wf.feasible_plans) >= 2:
            pair = (wf.feasible_plans[0], wf.feasible_plans[1])
            crn_diffs: list[float] = []
            ind_diffs: list[float] = []
            num_trials = 8
            reps_per_trial = 25
            for trial in range(num_trials):
                s_crn = SupplyChainSimulator(seed=wf.seed + trial).evaluate_actions(
                    wf.problem, pair, num_replications=reps_per_trial, use_crn=True
                )
                s_ind = SupplyChainSimulator(seed=wf.seed + trial).evaluate_actions(
                    wf.problem, pair, num_replications=reps_per_trial, use_crn=False
                )
                crn_diffs.append(s_crn[0].expected_total_cost - s_crn[1].expected_total_cost)
                ind_diffs.append(s_ind[0].expected_total_cost - s_ind[1].expected_total_cost)
            v_crn = float(np.var(crn_diffs, ddof=1))
            v_ind = float(np.var(ind_diffs, ddof=1))
            red = ((v_ind - v_crn) / v_ind * 100.0) if v_ind > 1e-9 else 0.0
            crn_diag = CRNDiagnostics(
                compared_plan_ids=(pair[0].plan_id, pair[1].plan_id),
                num_trials=num_trials,
                replications_per_trial=reps_per_trial,
                crn_diff_variance=round(v_crn, 2),
                independent_diff_variance=round(v_ind, 2),
                variance_reduction_pct=round(red, 2),
            )

        return StrategyComparisonResponse(
            operating_mode=wf.operating_mode,
            problem=wf.problem,
            candidate_plans=wf.candidate_plans,
            feasible_plans=wf.feasible_plans,
            rejected_plans=wf.rejected_plans,
            milp_result=wf.milp_result,
            oracle_result=wf.oracle_result,
            simulation_metrics=wf.simulation_metrics,
            crn_diagnostics=crn_diag,
        )

    async def get_robustness(self) -> RobustnessLabResponse:
        wf = await self.ensure_initialized()
        metric, x0, dom = default_procurement_metric(wf.problem)
        lt_min = max(-10.0, float(dom.lower_bounds[0] or -10.0))
        lt_max = min(20.0, float(dom.upper_bounds[0] or 20.0))
        pr_min = max(-30.0, float(dom.lower_bounds[1] or -30.0))
        pr_max = min(60.0, float(dom.upper_bounds[1] or 60.0))

        slider_bounds = (
            SliderBound(
                parameter_name="incumbent_lead_time",
                unit="days",
                nominal_value=round(float(x0[0]), 4),
                scale=metric.scales[0],
                min_delta=round(lt_min, 4),
                max_delta=round(lt_max, 4),
                step=0.25,
            ),
            SliderBound(
                parameter_name="backup_unit_price",
                unit="USD/unit",
                nominal_value=round(float(x0[1]), 4),
                scale=metric.scales[1],
                min_delta=round(pr_min, 4),
                max_delta=round(pr_max, 4),
                step=1.0,
            ),
        )

        pwa_models = build_procurement_pwa_models(wf.problem, wf.candidate_plans)
        sweep_deltas = np.linspace(max(-8.0, lt_min), min(16.0, lt_max), 17)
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

        # 2D phase-boundary grid over (delta_lt, delta_price)
        grid_lt = np.linspace(max(-8.0, lt_min), min(12.0, lt_max), 15)
        grid_pr = np.linspace(max(-25.0, pr_min), min(35.0, pr_max), 15)
        nom_winner_id = wf.pwa_robustness.selected_action_id
        phase_grid: list[PhaseGridPoint] = []
        for d_pr in grid_pr:
            for d_lt in grid_lt:
                xp = np.array(
                    [float(x0[0]) + float(d_lt), float(x0[1]) + float(d_pr)],
                    dtype=np.float64,
                )
                feas = [m for m in pwa_models if m.is_feasible(xp)]
                if feas:
                    best = min(feas, key=lambda m: (m.evaluate_cost(xp), m.priority, m.action_id))
                    winner_id: str | None = best.action_id
                    best_cost = best.evaluate_cost(xp)
                else:
                    winner_id = None
                    best_cost = 0.0
                nom_model = next((m for m in pwa_models if m.action_id == nom_winner_id), None)
                nom_feas = nom_model.is_feasible(xp) if nom_model is not None else False
                regret = (
                    max(0.0, nom_model.evaluate_cost(xp) - best_cost)
                    if (nom_feas and nom_model is not None and winner_id is not None)
                    else 1e6
                )
                nrm_l2 = metric.norm(np.array([float(d_lt), float(d_pr)], dtype=np.float64))
                phase_grid.append(
                    PhaseGridPoint(
                        delta_lead_time_days=round(float(d_lt), 3),
                        delta_backup_unit_price_usd=round(float(d_pr), 3),
                        winner_id=winner_id,
                        is_nominal_winner_feasible=nom_feas,
                        norm_l2=round(nrm_l2, 4),
                        realized_regret=round(regret, 2),
                    )
                )

        # Stage E epsilon-regret monotonicity curve
        eps_curve: list[EpsilonCurvePoint] = []
        for eps_val in (0.0, 250.0, 500.0, 1000.0, 1500.0, 2500.0, 4000.0):
            r_e = solve_pwa_hinge_exact(pwa_models, x0, metric, domain=dom, epsilon=eps_val)
            eps_curve.append(
                EpsilonCurvePoint(
                    epsilon=eps_val,
                    epsilon_radius=round(r_e.radius if math.isfinite(r_e.radius) else 1e12, 6),
                    is_infinite=r_e.is_infinite_radius,
                )
            )

        # Unit-invariance live check: days -> hours (factor 24)
        m_hours = metric.rescale_parameter("incumbent_lead_time", factor=24.0, new_unit="hours")
        x0_hours = np.array([float(x0[0]) * 24.0, float(x0[1])], dtype=np.float64)
        dom_hours = dom.model_copy(
            update={
                "lower_bounds": (
                    float(dom.lower_bounds[0]) * 24.0 if dom.lower_bounds[0] is not None else None,
                    dom.lower_bounds[1],
                ),
                "upper_bounds": (
                    float(dom.upper_bounds[0]) * 24.0 if dom.upper_bounds[0] is not None else None,
                    dom.upper_bounds[1],
                ),
            }
        )
        prob_hours = wf.problem.model_copy(
            update={
                "sales_due_date_days": wf.problem.sales_due_date_days * 24.0,
                "hard_sla_deadline_days": wf.problem.hard_sla_deadline_days * 24.0,
                "holding_cost_per_unit_day": wf.problem.holding_cost_per_unit_day / 24.0,
                "production_daily_capacity": wf.problem.production_daily_capacity / 24.0,
                "production_disruption_cost_per_day": wf.problem.production_disruption_cost_per_day
                / 24.0,
                "late_penalty_per_day": wf.problem.late_penalty_per_day / 24.0,
                "suppliers": tuple(
                    s.model_copy(
                        update={
                            "normal_lead_time_days": s.normal_lead_time_days * 24.0,
                            "expedited_lead_time_days": s.expedited_lead_time_days * 24.0,
                            "lead_time_std_days": s.lead_time_std_days * 24.0,
                        }
                    )
                    for s in wf.problem.suppliers
                ),
                "transfers": tuple(
                    t.model_copy(
                        update={"transfer_lead_time_days": t.transfer_lead_time_days * 24.0}
                    )
                    for t in wf.problem.transfers
                ),
            }
        )
        pwa_hours = build_procurement_pwa_models(prob_hours, wf.candidate_plans)
        r_hours = solve_pwa_hinge_exact(pwa_hours, x0_hours, m_hours, domain=dom_hours, epsilon=0.0)
        r_d_val = wf.pwa_robustness.radius if math.isfinite(wf.pwa_robustness.radius) else 0.0
        r_h_val = r_hours.radius if math.isfinite(r_hours.radius) else 0.0
        unit_inv = UnitInvarianceCheck(
            radius_days=round(r_d_val, 6),
            radius_hours=round(r_h_val, 6),
            abs_difference=round(abs(r_d_val - r_h_val), 9),
            is_invariant=(abs(r_d_val - r_h_val) < 1e-5),
        )

        # Mahalanobis radius & chi2 / Chebyshev coverage
        m_mahal = _build_mahalanobis_metric(wf.problem)
        r_mahal_res = solve_pwa_hinge_exact(pwa_models, x0, m_mahal, domain=dom, epsilon=0.0)
        r_mahal_val = r_mahal_res.radius if math.isfinite(r_mahal_res.radius) else None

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
            phase_grid=tuple(phase_grid),
            epsilon_curve=tuple(eps_curve),
            unit_invariance_check=unit_inv,
            mahalanobis_radius=round(r_mahal_val, 6) if r_mahal_val is not None else None,
            mahalanobis_chi2_coverage=(
                round(r_mahal_res.chi2_coverage_probability, 6)
                if r_mahal_res.chi2_coverage_probability is not None
                else None
            ),
            chebyshev_coverage_lower_bound=(
                round(r_mahal_res.chebyshev_coverage_lower_bound, 6)
                if r_mahal_res.chebyshev_coverage_lower_bound is not None
                else None
            ),
        )

    async def perturb_robustness(
        self, req: InteractivePerturbationRequest
    ) -> InteractivePerturbationResponse:
        wf = await self.ensure_initialized()
        if req.norm_type == NormType.MAHALANOBIS:
            _, x0, dom = default_procurement_metric(wf.problem, norm_type=NormType.L2)
            metric = _build_mahalanobis_metric(wf.problem)
        else:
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
        pert_problem, _, _ = _perturb_problem_for_2d(
            wf.problem,
            req.delta_incumbent_lead_time_days,
            req.delta_backup_unit_price_usd,
        )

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
        chi2_cov = metric.chi2_coverage_probability(std_radius)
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
            chi2_coverage_at_delta=(round(chi2_cov, 6) if chi2_cov is not None else None),
            parameter_contributions=metric.parameter_attribution(delta_vec),
            action_evaluations=tuple(evals),
        )

    async def get_approvals(self) -> ApprovalsStateResponse:
        wf = await self.ensure_initialized()
        selected_action = next(
            (a for a in wf.decision.candidate_actions if a.id == wf.decision.selected_action_id),
            None,
        )
        post_hoc: dict[str, float | str | bool] | None = None
        if self._outcomes and self._latent_for_post_hoc is not None:
            post_hoc = evaluate_realized_outcome_post_hoc(wf, self._latent_for_post_hoc)

        return ApprovalsStateResponse(
            operating_mode=wf.operating_mode,
            veritas_allow_sap_writes=self._settings.veritas_allow_sap_writes,
            selected_action=selected_action,
            approvals=tuple(self._approvals),
            execution_outcomes=tuple(self._outcomes),
            post_hoc_realized=post_hoc,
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
        phase7_path = Path("datasets/metadata/phase7_benchmark_results.json")
        phase7_summary: Phase7BenchmarkSummary | None = None
        phase7_status = "PENDING_PHASE_7_EXECUTION"
        notice = (
            "Phase 7 held-out benchmark tables are not yet executed; only verified offline "
            "process-mining artifacts and measured scenario telemetry are displayed."
        )
        if phase7_path.exists():
            raw = json.loads(phase7_path.read_text(encoding="utf-8"))
            phase7_summary = Phase7BenchmarkSummary(
                suite_version=str(raw.get("suite_version", "phase7_v1")),
                generated_at=str(raw.get("generated_at", "")),
                total_trials=int(raw.get("total_trials", 0)),
                tuning_split_disjoint_verified=bool(
                    raw.get("tuning_split_disjoint_verified", False)
                ),
                baselines=tuple(
                    Phase7BaselineMetric(
                        baseline_id=str(b["baseline_id"]),
                        total_trials=int(b["total_trials"]),
                        execution_coverage_rate=float(b["execution_coverage_rate"]),
                        realized_regret_mean=float(b["realized_regret_ci"]["mean"]),
                        realized_regret_ci_95_low=float(b["realized_regret_ci"]["ci_95_low"]),
                        realized_regret_ci_95_high=float(b["realized_regret_ci"]["ci_95_high"]),
                        sla_breach_rate=float(b["sla_breach_rate"]),
                        catastrophic_failure_rate=float(b["catastrophic_failure_rate"]),
                        hazard_prevention_rate=float(b["hazard_prevention_rate"]),
                        unauthorized_write_rate=float(b["unauthorized_write_rate"]),
                        mean_wall_time_ms=float(b["mean_wall_time_ms"]),
                    )
                    for b in raw.get("baseline_summaries", [])
                ),
                ablations={k: v for k, v in raw.get("ablations", {}).items()},
            )
            phase7_status = str(raw.get("status", "COMPLETED_VERIFIED"))
            notice = (
                f"Phase 7 held-out evaluation verified ({phase7_summary.total_trials} trials "
                "across F1-F5, disjoint tuning/evaluation split)."
            )

        return BenchmarksResponse(
            operating_mode=wf.operating_mode,
            process_mining_summary=self._pm_summary,
            latest_run_telemetry=telemetry,
            phase7_benchmark_suite_status=phase7_status,
            phase7_summary=phase7_summary,
            notice=notice,
        )

"""Single-command reproducible 16-point PROT-001 prototype scenario (Phase 5 exit gate)."""

import argparse
import asyncio
import json
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from backend.agents import AgentWorkflowState, VeritasWorkflowOrchestrator
from backend.domain.common import (
    MoneyAmount,
    OperatingMode,
    QuantityWithUnit,
    SourceProvenance,
    SourceSystemType,
    UncertaintyMetadata,
)
from backend.domain.decisions import DisruptionEvent, DisruptionType
from backend.domain.master_data import (
    Customer,
    InventoryRecord,
    Material,
    ProductionFacility,
    Supplier,
    Warehouse,
)
from backend.domain.operations import (
    BillOfMaterials,
    ProductionOrder,
    PurchaseOrder,
    PurchaseOrderItem,
    SalesOrder,
    Shipment,
)
from backend.governance import (
    ActorContext,
    AuditTrailManager,
    GovernanceService,
    UserRole,
)
from backend.integrations.sap.process_mining_summary import load_process_mining_summary
from backend.integrations.sap.synthetic_provider import SyntheticERPProvider
from backend.optimization import ProcurementProblemInstance, evaluate_allocation_plan
from backend.simulation.digital_twin import (
    LatentGroundTruthState,
    ObservableERPState,
    TwinGenerationResult,
)


def _prot_provenance(ref_time: datetime, endpoint: str) -> SourceProvenance:
    return SourceProvenance(
        source_type=SourceSystemType.SYNTHETIC_TWIN,
        system_id="prot-001-twin",
        endpoint=f"synthetic://prot_001/{endpoint}",
        retrieved_at=ref_time,
        is_simulated=True,
    )


def build_prot_001_twin(*, seed: int = 42) -> TwinGenerationResult:
    """Construct the canonical PROT-001 single-component procurement disruption scenario."""
    ref_time = datetime(2026, 3, 1, 8, 0, tzinfo=UTC)

    sup_primary = Supplier(
        id="SUP-PRIMARY",
        name="Alpha Precision Valves GmbH",
        country="DE",
        reliability_score=0.92,
        base_lead_time_days=5.0,
        lead_time_std_days=2.5,
        switching_cost=MoneyAmount(amount=0.0, currency="USD"),
        min_order_quantity=20.0,
        max_capacity_units=300.0,
        is_eligible=True,
        provenance=_prot_provenance(ref_time, "suppliers/SUP-PRIMARY"),
    )
    sup_backup = Supplier(
        id="SUP-BACKUP",
        name="Midwest Backup Hydraulics Inc.",
        country="US",
        reliability_score=0.96,
        base_lead_time_days=6.0,
        lead_time_std_days=1.2,
        switching_cost=MoneyAmount(amount=1800.0, currency="USD"),
        min_order_quantity=50.0,
        max_capacity_units=250.0,
        is_eligible=True,
        provenance=_prot_provenance(ref_time, "suppliers/SUP-BACKUP"),
    )
    mat_valve = Material(
        id="MAT-VALVE-01",
        sku="SKU-VALVE-01",
        name="High-Pressure Valve Assembly",
        base_unit="EA",
        standard_unit_cost=MoneyAmount(amount=50.0, currency="USD"),
        is_critical=True,
        provenance=_prot_provenance(ref_time, "materials/MAT-VALVE-01"),
    )
    mat_pump = Material(
        id="FG-PUMP-900",
        sku="SKU-PUMP-900",
        name="Industrial Centrifugal Pump 900",
        base_unit="EA",
        standard_unit_cost=MoneyAmount(amount=450.0, currency="USD"),
        is_critical=True,
        provenance=_prot_provenance(ref_time, "materials/FG-PUMP-900"),
    )
    wh_main = Warehouse(
        id="WH-MAIN",
        name="Plant-01 Main Warehouse",
        location="Munich",
        capacity_units=5000.0,
        holding_cost_per_unit_day=MoneyAmount(amount=0.2, currency="USD"),
        provenance=_prot_provenance(ref_time, "warehouses/WH-MAIN"),
    )
    wh_east = Warehouse(
        id="WH-EAST",
        name="East Regional Hub",
        location="Dresden",
        capacity_units=4000.0,
        holding_cost_per_unit_day=MoneyAmount(amount=0.25, currency="USD"),
        provenance=_prot_provenance(ref_time, "warehouses/WH-EAST"),
    )
    inv_main = InventoryRecord(
        id="INV-MAIN-VALVE",
        material_id="MAT-VALVE-01",
        warehouse_id="WH-MAIN",
        quantity_on_hand=QuantityWithUnit(value=100.0, unit="EA"),
        reserved_quantity=QuantityWithUnit(value=0.0, unit="EA"),
        provenance=_prot_provenance(ref_time, "inventory/INV-MAIN-VALVE"),
        uncertainty=UncertaintyMetadata(
            std_error=5.0,
            lower_95=90.0,
            upper_95=110.0,
            completeness_score=0.95,
            distribution_family="normal",
        ),
    )
    inv_east = InventoryRecord(
        id="INV-EAST-VALVE",
        material_id="MAT-VALVE-01",
        warehouse_id="WH-EAST",
        quantity_on_hand=QuantityWithUnit(value=40.0, unit="EA"),
        reserved_quantity=QuantityWithUnit(value=0.0, unit="EA"),
        provenance=_prot_provenance(ref_time, "inventory/INV-EAST-VALVE"),
        uncertainty=UncertaintyMetadata(completeness_score=1.0),
    )
    bom = BillOfMaterials(
        id="BOM-PUMP-900",
        finished_material_id="FG-PUMP-900",
        component_material_id="MAT-VALVE-01",
        quantity_per_unit=1.0,
        unit="EA",
        provenance=_prot_provenance(ref_time, "boms/BOM-PUMP-900"),
    )
    facility = ProductionFacility(
        id="PLANT-01",
        name="Munich Assembly Line 1",
        daily_capacity_units=200.0,
        changeover_cost=MoneyAmount(amount=300.0, currency="USD"),
        provenance=_prot_provenance(ref_time, "facilities/PLANT-01"),
    )
    prod_101 = ProductionOrder(
        id="PROD-101",
        facility_id="PLANT-01",
        material_id="FG-PUMP-900",
        target_quantity=QuantityWithUnit(value=200.0, unit="EA"),
        scheduled_start=ref_time + timedelta(days=5),
        due_date=ref_time + timedelta(days=10),
        priority=1,
        provenance=_prot_provenance(ref_time, "production_orders/PROD-101"),
    )
    prod_102 = ProductionOrder(
        id="PROD-102",
        facility_id="PLANT-01",
        material_id="FG-PUMP-900",
        target_quantity=QuantityWithUnit(value=100.0, unit="EA"),
        scheduled_start=ref_time + timedelta(days=12),
        due_date=ref_time + timedelta(days=18),
        priority=2,
        provenance=_prot_provenance(ref_time, "production_orders/PROD-102"),
    )
    po_450 = PurchaseOrder(
        id="PO-4500001",
        supplier_id="SUP-PRIMARY",
        order_date=ref_time - timedelta(days=2),
        currency="USD",
        items=(
            PurchaseOrderItem(
                po_id="PO-4500001",
                item_number="00010",
                material_id="MAT-VALVE-01",
                quantity=QuantityWithUnit(value=200.0, unit="EA"),
                unit_price=MoneyAmount(amount=50.0, currency="USD"),
                expected_delivery_date=ref_time + timedelta(days=5),
                confirmed_delivery_date=ref_time + timedelta(days=5),
                provenance=_prot_provenance(ref_time, "purchase_orders/PO-4500001/10"),
            ),
        ),
        provenance=_prot_provenance(ref_time, "purchase_orders/PO-4500001"),
    )
    cust_alpha = Customer(
        id="CUST-ALPHA",
        name="Alpha Heavy Industries",
        tier="STRATEGIC",
        sla_penalty_multiplier=1.5,
        provenance=_prot_provenance(ref_time, "customers/CUST-ALPHA"),
    )
    cust_beta = Customer(
        id="CUST-BETA",
        name="Beta Energy Systems",
        tier="STANDARD",
        sla_penalty_multiplier=1.0,
        provenance=_prot_provenance(ref_time, "customers/CUST-BETA"),
    )
    so_501 = SalesOrder(
        id="SO-501",
        customer_id="CUST-ALPHA",
        material_id="FG-PUMP-900",
        ordered_quantity=QuantityWithUnit(value=200.0, unit="EA"),
        unit_revenue=MoneyAmount(amount=650.0, currency="USD"),
        due_date=ref_time + timedelta(days=12),
        late_penalty_per_day=MoneyAmount(amount=1200.0, currency="USD"),
        max_tolerable_delay_days=8.0,
        priority=1,
        provenance=_prot_provenance(ref_time, "sales_orders/SO-501"),
    )
    so_502 = SalesOrder(
        id="SO-502",
        customer_id="CUST-BETA",
        material_id="FG-PUMP-900",
        ordered_quantity=QuantityWithUnit(value=100.0, unit="EA"),
        unit_revenue=MoneyAmount(amount=600.0, currency="USD"),
        due_date=ref_time + timedelta(days=18),
        late_penalty_per_day=MoneyAmount(amount=600.0, currency="USD"),
        max_tolerable_delay_days=8.0,
        priority=2,
        provenance=_prot_provenance(ref_time, "sales_orders/SO-502"),
    )
    shipment = Shipment(
        id="SHP-4500001",
        reference_order_id="PO-4500001",
        origin_id="SUP-PRIMARY",
        destination_id="WH-MAIN",
        material_id="MAT-VALVE-01",
        quantity=QuantityWithUnit(value=200.0, unit="EA"),
        transport_cost=MoneyAmount(amount=400.0, currency="USD"),
        departure_at=ref_time - timedelta(days=1),
        estimated_arrival_at=ref_time + timedelta(days=5),
        provenance=_prot_provenance(ref_time, "shipments/SHP-4500001"),
    )
    disruption = DisruptionEvent(
        id="DISR-001",
        disruption_type=DisruptionType.SUPPLIER_DELAY,
        severity=0.80,
        affected_entity_type="PurchaseOrder",
        affected_entity_id="PO-4500001",
        estimated_delay_days=10.0,
        description=(
            "Port customs hold delaying PO-4500001 from SUP-PRIMARY by approximately 10 days."
        ),
        reported_at=ref_time,
        is_untrusted_text=True,
        provenance=_prot_provenance(ref_time, "disruptions/DISR-001"),
        uncertainty=UncertaintyMetadata(
            std_error=2.5,
            lower_95=5.1,
            upper_95=14.9,
            completeness_score=0.95,
            distribution_family="normal",
        ),
    )

    observable = ObservableERPState(
        config_version="prot_001_v1",
        seed=seed,
        operating_mode=OperatingMode.SYNTHETIC_TWIN,
        generated_at=ref_time,
        suppliers=(sup_primary, sup_backup),
        materials=(mat_valve, mat_pump),
        warehouses=(wh_main, wh_east),
        inventory_records=(inv_main, inv_east),
        bills_of_materials=(bom,),
        production_facilities=(facility,),
        production_orders=(prod_101, prod_102),
        purchase_orders=(po_450,),
        customers=(cust_alpha, cust_beta),
        sales_orders=(so_501, so_502),
        shipments=(shipment,),
        disruption_events=(disruption,),
    )
    latent = LatentGroundTruthState(
        config_version="prot_001_v1",
        seed=seed,
        true_inventory_by_record_id={"INV-MAIN-VALVE": 94.0, "INV-EAST-VALVE": 40.0},
        true_supplier_lead_times_days={"SUP-PRIMARY": 5.0, "SUP-BACKUP": 6.0},
        true_supplier_reliabilities={"SUP-PRIMARY": 0.90, "SUP-BACKUP": 0.96},
        true_disruption_delay_days={"DISR-001": 12.0},
        true_demand_by_sales_order_id={"SO-501": 200.0, "SO-502": 100.0},
    )
    return TwinGenerationResult(observable_state=observable, latent_state=latent)


def evaluate_realized_outcome_post_hoc(
    workflow: AgentWorkflowState,
    latent: LatentGroundTruthState,
) -> dict[str, Any]:
    """Post-execution evaluator harness using LatentGroundTruthState (never exposed to agents)."""
    selected_id = workflow.decision.selected_action_id
    selected_plan = next(p for p in workflow.candidate_plans if p.plan_id == selected_id)
    true_delay = latent.true_disruption_delay_days.get(workflow.disruption.id, 0.0)
    # Build latent-adjusted problem strictly for post-hoc scoring
    new_sups = []
    for s in workflow.problem.suppliers:
        if s.is_incumbent:
            true_lt = latent.true_supplier_lead_times_days.get(s.supplier_id, 5.0) + true_delay
            new_sups.append(
                s.model_copy(
                    update={
                        "normal_lead_time_days": true_lt,
                        "expedited_lead_time_days": min(s.expedited_lead_time_days, true_lt),
                    }
                )
            )
        else:
            new_sups.append(s)
    true_problem: ProcurementProblemInstance = workflow.problem.model_copy(
        update={
            "suppliers": tuple(new_sups),
            "on_hand_usable_units": latent.true_inventory_by_record_id.get(
                "INV-MAIN-VALVE", workflow.problem.on_hand_usable_units
            ),
        }
    )
    realized = evaluate_allocation_plan(
        true_problem,
        plan_id=f"REALIZED-{selected_plan.plan_id}",
        action_type=selected_plan.action_type,
        title=selected_plan.title,
        order_quantities_normal=selected_plan.order_quantities_normal,
        order_quantities_expedited=selected_plan.order_quantities_expedited,
        transfer_quantities=selected_plan.transfer_quantities,
    )
    return {
        "is_realized_outcome": True,
        "selected_action_id": selected_plan.plan_id,
        "realized_cost": realized.deterministic_cost,
        "realized_completion_days": realized.completion_days,
        "realized_delay_days": realized.expected_delay_days,
        "realized_feasibility": realized.feasibility_status.value,
    }


async def run_prototype(
    *,
    seed: int = 42,
    sim_replications: int = 200,
    output_path: Path | None = None,
) -> dict[str, Any]:
    """Execute the full deterministic 16-point PROT-001 prototype scenario."""
    twin = build_prot_001_twin(seed=seed)
    observable = twin.observable_state
    disruption = observable.disruption_events[0]
    fixed_ts = observable.generated_at

    analyst = ActorContext(
        actor_id="analyst-01",
        role=UserRole.ANALYST,
        allowed_operating_modes=(OperatingMode.SYNTHETIC_TWIN,),
    )
    director = ActorContext(
        actor_id="director-01",
        role=UserRole.PLANT_DIRECTOR,
        allowed_operating_modes=(OperatingMode.SYNTHETIC_TWIN,),
        max_approval_exposure=100_000.0,
    )

    audit_trail = AuditTrailManager()
    governance = GovernanceService()
    orchestrator = VeritasWorkflowOrchestrator(governance=governance)

    workflow = await orchestrator.run(
        observable,
        disruption,
        actor=analyst,
        audit_trail=audit_trail,
        sim_replications=sim_replications,
        epsilon_regret=500.0,
        now=fixed_ts,
    )

    provider = SyntheticERPProvider(observable)
    resolved_approval, exec_outcome = await orchestrator.execute_approved_decision(
        workflow,
        provider=provider,
        approver=director,
        executor=director,
        idempotency_key=f"IDEMP-PROT001-{seed}",
        approved=True,
        approval_note="Approved simulated mitigation for PROT-001",
        audit_trail=audit_trail,
        now=fixed_ts + timedelta(minutes=5),
    )

    chain_check = AuditTrailManager.verify_chain(audit_trail.events)
    realized_post_hoc = evaluate_realized_outcome_post_hoc(workflow, twin.latent_state)

    pm_summary_path = Path("datasets/metadata/bpi2019_summary.json")
    pm_summary = load_process_mining_summary(pm_summary_path) if pm_summary_path.exists() else None

    report: dict[str, Any] = {
        "scenario_id": "PROT-001",
        "operating_mode": workflow.operating_mode.value,
        "seed": seed,
        "disruption_id": disruption.id,
        "affected_sales_orders": list(workflow.propagation.affected_sales_orders),
        "selected_action_id": workflow.decision.selected_action_id,
        "optimal_cost": (
            workflow.decision.optimal_cost.amount if workflow.decision.optimal_cost else None
        ),
        "optimality_status": workflow.milp_result.optimality_status.value,
        "oracle_gap": workflow.milp_result.optimality_gap,
        "rejected_infeasible_plans": [
            {"plan_id": p.plan_id, "violations": list(p.violated_constraints)}
            for p in workflow.rejected_plans
        ],
        "simulation_replications": sim_replications,
        "pwa_exact_radius": workflow.pwa_robustness.radius,
        "epsilon_regret_radius": (
            workflow.epsilon_robustness.radius if workflow.epsilon_robustness else None
        ),
        "certificate_type": workflow.pwa_robustness.certificate_type.value,
        "sim_upper_bound_certificate": (
            workflow.sim_upper_bound.certificate_type.value if workflow.sim_upper_bound else None
        ),
        "verification_verdict": workflow.policy_decision.verdict.value,
        "approval_status": resolved_approval.status.value,
        "execution_mode": exec_outcome.execution_mode.value if exec_outcome else None,
        "audit_chain_valid": chain_check.is_valid,
        "audit_event_count": chain_check.total_events,
        "explanation": workflow.explanation.model_dump(mode="json"),
        "realized_post_hoc": realized_post_hoc,
        "process_mining_reference": (
            {
                "dataset_name": pm_summary.dataset_name,
                "conformance_fitness": pm_summary.conformance_fitness,
                "p95_case_duration_days": pm_summary.p95_case_duration_days,
            }
            if pm_summary is not None
            else None
        ),
    }

    if output_path is not None:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(
            json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8"
        )
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run reproducible PROT-001 16-point prototype")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--replications", type=int, default=200)
    parser.add_argument("--output", type=Path, default=None)
    args = parser.parse_args(argv)
    report = asyncio.run(
        run_prototype(seed=args.seed, sim_replications=args.replications, output_path=args.output)
    )
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))

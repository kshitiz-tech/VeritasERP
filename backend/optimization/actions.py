"""Feasible candidate mitigation strategy generation and domain conversion."""

from backend.domain.common import (
    MoneyAmount,
    SourceProvenance,
    SourceSystemType,
)
from backend.domain.decisions import BusinessAction, FeasibilityStatus
from backend.optimization.models import (
    MitigationAllocationPlan,
    ProcurementProblemInstance,
    evaluate_allocation_plan,
)


def generate_candidate_actions(
    problem: ProcurementProblemInstance,
) -> tuple[MitigationAllocationPlan, ...]:
    """Generate structured mitigation strategies and evaluate exact feasibility/costs."""
    net_needed = max(0.0, problem.required_quantity - problem.on_hand_usable_units)
    incumbent = next((s for s in problem.suppliers if s.is_incumbent), problem.suppliers[0])
    backups = [
        s for s in problem.suppliers if s.supplier_id != incumbent.supplier_id and s.is_eligible
    ]
    candidates: list[MitigationAllocationPlan] = []

    if net_needed <= 1e-9:
        candidates.append(
            evaluate_allocation_plan(
                problem,
                plan_id="ACT-USE-ONHAND",
                action_type="USE_ON_HAND_INVENTORY",
                title="Fulfill requirement from existing on-hand inventory",
            )
        )
        return tuple(candidates)

    # 1. WAIT: retain incumbent supplier at normal delayed lead time
    candidates.append(
        evaluate_allocation_plan(
            problem,
            plan_id="ACT-WAIT",
            action_type="WAIT_FOR_INCUMBENT",
            title=f"Wait for incumbent {incumbent.supplier_id} normal shipment",
            order_quantities_normal={incumbent.supplier_id: net_needed},
        )
    )

    # 2. EXPEDITE: expedite incumbent PO
    candidates.append(
        evaluate_allocation_plan(
            problem,
            plan_id="ACT-EXPEDITE",
            action_type="EXPEDITE_INCUMBENT",
            title=f"Expedite shipment from incumbent {incumbent.supplier_id}",
            order_quantities_expedited={incumbent.supplier_id: net_needed},
        )
    )

    # 3. SWITCH_SUPPLIER: source 100% of net requirement from each eligible backup
    for backup in backups:
        candidates.append(
            evaluate_allocation_plan(
                problem,
                plan_id=f"ACT-SWITCH-{backup.supplier_id}",
                action_type="SWITCH_SUPPLIER",
                title=f"Switch procurement to backup supplier {backup.supplier_id}",
                order_quantities_normal={backup.supplier_id: net_needed},
            )
        )

    # 4. TRANSFER_AND_SPLIT: pull available warehouse transfers + split remainder
    total_tr = sum(t.available_units for t in problem.transfers)
    if total_tr > 0.0:
        transfer_alloc: dict[str, float] = {}
        remaining = net_needed
        sorted_transfers = sorted(
            problem.transfers, key=lambda x: (x.transfer_cost_per_unit, x.warehouse_id)
        )
        for tr in sorted_transfers:
            take = min(remaining, tr.available_units)
            if take > 1e-9:
                transfer_alloc[tr.warehouse_id] = take
                remaining -= take
        if remaining <= 1e-9:
            candidates.append(
                evaluate_allocation_plan(
                    problem,
                    plan_id="ACT-REDISTRIBUTE-ONLY",
                    action_type="REDISTRIBUTE_INVENTORY",
                    title="Redistribute warehouse inventory to cover entire shortfall",
                    transfer_quantities=transfer_alloc,
                )
            )
        else:
            candidates.append(
                evaluate_allocation_plan(
                    problem,
                    plan_id="ACT-TRANSFER-EXPEDITE",
                    action_type="TRANSFER_AND_EXPEDITE",
                    title="Redistribute warehouse inventory and expedite remainder",
                    order_quantities_expedited={incumbent.supplier_id: remaining},
                    transfer_quantities=transfer_alloc,
                )
            )
            for backup in backups:
                candidates.append(
                    evaluate_allocation_plan(
                        problem,
                        plan_id=f"ACT-TRANSFER-SWITCH-{backup.supplier_id}",
                        action_type="TRANSFER_AND_SWITCH",
                        title=(
                            f"Redistribute inventory and source remainder from {backup.supplier_id}"
                        ),
                        order_quantities_normal={backup.supplier_id: remaining},
                        transfer_quantities=transfer_alloc,
                    )
                )

    return tuple(candidates)


def plan_to_business_action(
    plan: MitigationAllocationPlan,
    *,
    material_id: str,
    source_type: SourceSystemType = SourceSystemType.SYNTHETIC_TWIN,
) -> BusinessAction:
    """Convert an evaluated MitigationAllocationPlan into a validated BusinessAction."""
    targets = tuple(
        sorted({material_id, *plan.selected_suppliers, *plan.transfer_quantities.keys()})
    )
    return BusinessAction(
        id=plan.plan_id,
        action_type=plan.action_type,
        title=plan.title,
        target_entity_ids=targets,
        parameters={
            "order_quantities_normal": plan.order_quantities_normal,
            "order_quantities_expedited": plan.order_quantities_expedited,
            "transfer_quantities": plan.transfer_quantities,
            "material_ready_days": plan.material_ready_days,
            "completion_days": plan.completion_days,
        },
        estimated_cost=MoneyAmount(amount=plan.deterministic_cost, currency="USD"),
        cost_breakdown=plan.cost_breakdown,
        expected_delay_days=plan.expected_delay_days,
        feasibility_status=plan.feasibility_status,
        violated_constraints=plan.violated_constraints,
        provenance=SourceProvenance(
            source_type=source_type,
            system_id="veritas-optimizer",
            endpoint="deterministic://optimization/plan",
            is_simulated=(source_type == SourceSystemType.SYNTHETIC_TWIN),
        ),
    )


def summarize_feasible_and_rejected(
    plans: tuple[MitigationAllocationPlan, ...],
) -> tuple[tuple[MitigationAllocationPlan, ...], tuple[MitigationAllocationPlan, ...]]:
    """Partition candidate plans into feasible (sorted by cost) and infeasible."""
    feasible = sorted(
        (p for p in plans if p.feasibility_status == FeasibilityStatus.FEASIBLE),
        key=lambda p: (p.deterministic_cost, p.plan_id),
    )
    infeasible = sorted(
        (p for p in plans if p.feasibility_status == FeasibilityStatus.INFEASIBLE),
        key=lambda p: p.plan_id,
    )
    return tuple(feasible), tuple(infeasible)

"""Bridge connecting Phase 3 ProcurementProblemInstance plans to Phase 4 robustness models."""

from collections.abc import Callable, Sequence

import numpy as np
from numpy.typing import NDArray

from backend.domain.decisions import FeasibilityStatus
from backend.optimization.models import (
    MitigationAllocationPlan,
    ProcurementProblemInstance,
    evaluate_allocation_plan,
)
from backend.robustness.bounds import HingeTerm, PiecewiseAffineActionModel
from backend.robustness.metrics import AdmissibleDomain, NormType, PerturbationMetric
from backend.robustness.models import LinearConstraint, NonlinearActionModel


def default_procurement_metric(
    problem: ProcurementProblemInstance,
    *,
    backup_supplier_id: str | None = None,
    norm_type: NormType = NormType.L2,
) -> tuple[PerturbationMetric, NDArray[np.float64], AdmissibleDomain]:
    """Build standard 2D unit-scaled space x=[incumbent_lead_time_days, backup_unit_price_usd]."""
    incumbent = next((s for s in problem.suppliers if s.is_incumbent), problem.suppliers[0])
    backups = [
        s for s in problem.suppliers if s.supplier_id != incumbent.supplier_id and s.is_eligible
    ]
    if backup_supplier_id is not None:
        backup = next(s for s in problem.suppliers if s.supplier_id == backup_supplier_id)
    elif backups:
        backup = backups[0]
    else:
        backup = incumbent

    lt_scale = max(0.5, incumbent.lead_time_std_days or 2.0)
    price_scale = max(1.0, 0.1 * backup.unit_price)
    metric = PerturbationMetric(
        parameter_names=("incumbent_lead_time", "backup_unit_price"),
        units_map={"incumbent_lead_time": "days", "backup_unit_price": "USD/unit"},
        norm_type=norm_type,
        scales=(lt_scale, price_scale),
        description=(
            "Standardized procurement uncertainty (lead_time[days], backup_price[USD/unit])"
        ),
    )
    x0 = np.array([incumbent.normal_lead_time_days, backup.unit_price], dtype=np.float64)
    domain = AdmissibleDomain(
        dimension=2,
        lower_bounds=(
            max(-incumbent.normal_lead_time_days, -(incumbent.normal_lead_time_days - 0.1)),
            -backup.unit_price,
        ),
        upper_bounds=(30.0, backup.unit_price * 3.0),
    )
    return metric, x0, domain


def build_procurement_pwa_models(
    problem: ProcurementProblemInstance,
    plans: Sequence[MitigationAllocationPlan],
    *,
    backup_supplier_id: str | None = None,
) -> tuple[PiecewiseAffineActionModel, ...]:
    """Convert evaluated procurement plans into exact PWA hinge models over (lead_time, price)."""
    incumbent = next((s for s in problem.suppliers if s.is_incumbent), problem.suppliers[0])
    backups = [
        s for s in problem.suppliers if s.supplier_id != incumbent.supplier_id and s.is_eligible
    ]
    if backup_supplier_id is not None:
        backup = next(s for s in problem.suppliers if s.supplier_id == backup_supplier_id)
    elif backups:
        backup = backups[0]
    else:
        backup = incumbent

    sup_map = {s.supplier_id: s for s in problem.suppliers}
    tr_map = {t.warehouse_id: t for t in problem.transfers}
    prod_dur = problem.required_quantity / problem.production_daily_capacity
    late_rate = problem.production_disruption_cost_per_day + problem.late_penalty_per_day

    models: list[PiecewiseAffineActionModel] = []
    for idx, plan in enumerate(plans):
        # Compute fixed components not dependent on incumbent normal lead time or backup price
        q_backup = plan.order_quantities_normal.get(
            backup.supplier_id, 0.0
        ) + plan.order_quantities_expedited.get(backup.supplier_id, 0.0)
        uses_inc_normal = (
            plan.order_quantities_normal.get(incumbent.supplier_id, 0.0) > 1e-9
            and problem.required_quantity > problem.on_hand_usable_units
        )

        # Cash outlay = q_backup * x_1 + const_cash
        const_cash = 0.0
        for sid in plan.selected_suppliers:
            quote = sup_map[sid]
            qn = plan.order_quantities_normal.get(sid, 0.0)
            qe = plan.order_quantities_expedited.get(sid, 0.0)
            if sid == backup.supplier_id:
                const_cash += quote.shipping_cost_per_unit * (qn + qe)
            else:
                const_cash += (quote.unit_price + quote.shipping_cost_per_unit) * (qn + qe)
            const_cash += quote.expedite_unit_surcharge * qe
            if not quote.is_incumbent:
                const_cash += quote.switching_cost
        for wid, qty_tr in plan.transfer_quantities.items():
            const_cash += tr_map[wid].transfer_cost_per_unit * qty_tr

        # Fixed arrivals other than incumbent normal shipment
        other_arrivals: list[float] = []
        if problem.required_quantity > problem.on_hand_usable_units:
            for sid, qn in plan.order_quantities_normal.items():
                if qn > 1e-9 and sid != incumbent.supplier_id:
                    other_arrivals.append(sup_map[sid].normal_lead_time_days)
            for sid, qe in plan.order_quantities_expedited.items():
                if qe > 1e-9:
                    other_arrivals.append(sup_map[sid].expedited_lead_time_days)
            for wid, qtr in plan.transfer_quantities.items():
                if qtr > 1e-9:
                    other_arrivals.append(tr_map[wid].transfer_lead_time_days)
        other_max_arrival = max(other_arrivals) if other_arrivals else 0.0

        total_supply = (
            problem.on_hand_usable_units
            + sum(plan.order_quantities_normal.values())
            + sum(plan.order_quantities_expedited.values())
            + sum(plan.transfer_quantities.values())
        )
        shortfall = max(0.0, problem.required_quantity - total_supply)
        excess = max(0.0, total_supply - problem.required_quantity)
        const_hold_excess = problem.holding_cost_per_unit_day * excess
        const_shortfall = problem.shortfall_penalty_per_unit * shortfall

        constraints: list[LinearConstraint] = []
        if problem.budget_limit is not None:
            constraints.append(
                LinearConstraint(
                    label=f"BUDGET_LIMIT:{plan.plan_id}",
                    coeffs=(0.0, float(q_backup)),
                    offset=const_cash - problem.budget_limit,
                )
            )
        if uses_inc_normal:
            # max(x_0, other_max_arrival) + prod_dur <= hard_sla
            if other_max_arrival + prod_dur > problem.hard_sla_deadline_days + 1e-9:
                constraints.append(
                    LinearConstraint(
                        label=f"HARD_SLA_OTHER:{plan.plan_id}",
                        coeffs=(0.0, 0.0),
                        offset=1.0,
                    )
                )
            else:
                constraints.append(
                    LinearConstraint(
                        label=f"HARD_SLA:{plan.plan_id}",
                        coeffs=(1.0, 0.0),
                        offset=prod_dur - problem.hard_sla_deadline_days,
                    )
                )
        elif plan.completion_days > problem.hard_sla_deadline_days + 1e-9:
            constraints.append(
                LinearConstraint(
                    label=f"HARD_SLA_STATIC:{plan.plan_id}",
                    coeffs=(0.0, 0.0),
                    offset=1.0,
                )
            )

        # Preserve any non-budget, non-SLA static violations (e.g., MOQ, capacity, shortfall)
        for v in plan.violated_constraints:
            if not v.startswith(("BUDGET_LIMIT", "HARD_SLA_DEADLINE")):
                constraints.append(LinearConstraint(label=v[:128], coeffs=(0.0, 0.0), offset=1.0))

        hinges: list[HingeTerm] = []
        if uses_inc_normal:
            # material_ready = other_max_arrival + max(0, x_0 - other_max_arrival)
            # holding on-hand = h * I * (other_max_arrival + max(0, x_0 - other_max_arrival))
            # lateness = max(0, max(x_0, other_max_arrival) + prod_dur - due)
            # When other_max_arrival + prod_dur <= due:
            # lateness = max(0, x_0 + prod_dur - due) (single hinge!)
            hold_onhand_rate = problem.holding_cost_per_unit_day * problem.on_hand_usable_units
            base_bias = (
                const_cash
                + const_hold_excess
                + const_shortfall
                + hold_onhand_rate * other_max_arrival
            )
            if hold_onhand_rate > 0.0:
                hinges.append(
                    HingeTerm(
                        label=f"HOLD_ONHAND:{plan.plan_id}",
                        multiplier=hold_onhand_rate,
                        coeffs=(1.0, 0.0),
                        offset=-other_max_arrival,
                    )
                )
            if other_max_arrival + prod_dur <= problem.sales_due_date_days:
                if late_rate > 0.0:
                    hinges.append(
                        HingeTerm(
                            label=f"LATENESS:{plan.plan_id}",
                            multiplier=late_rate,
                            coeffs=(1.0, 0.0),
                            offset=prod_dur - problem.sales_due_date_days,
                        )
                    )
            else:
                # Already late from other_max_arrival; extra lateness above other_max_arrival
                base_lateness = other_max_arrival + prod_dur - problem.sales_due_date_days
                base_bias += late_rate * base_lateness
                if late_rate > 0.0:
                    hinges.append(
                        HingeTerm(
                            label=f"EXTRA_LATENESS:{plan.plan_id}",
                            multiplier=late_rate,
                            coeffs=(1.0, 0.0),
                            offset=-other_max_arrival,
                        )
                    )
        else:
            mat_ready = (
                other_max_arrival
                if problem.required_quantity > problem.on_hand_usable_units
                else 0.0
            )
            lateness = max(0.0, mat_ready + prod_dur - problem.sales_due_date_days)
            base_bias = (
                const_cash
                + const_hold_excess
                + const_shortfall
                + problem.holding_cost_per_unit_day * problem.on_hand_usable_units * mat_ready
                + late_rate * lateness
            )

        models.append(
            PiecewiseAffineActionModel(
                action_id=plan.plan_id,
                title=plan.title,
                weights=(0.0, float(q_backup)),
                bias=base_bias,
                hinges=tuple(hinges),
                constraints=tuple(constraints),
                priority=idx,
            )
        )
    return tuple(models)


def build_procurement_nonlinear_models(
    problem: ProcurementProblemInstance,
    plans: Sequence[MitigationAllocationPlan],
    *,
    backup_supplier_id: str | None = None,
) -> tuple[NonlinearActionModel, ...]:
    """Wrap exact Phase 3 `evaluate_allocation_plan` as NonlinearActionModels for Stage D/E."""
    incumbent = next((s for s in problem.suppliers if s.is_incumbent), problem.suppliers[0])
    backups = [
        s for s in problem.suppliers if s.supplier_id != incumbent.supplier_id and s.is_eligible
    ]
    if backup_supplier_id is not None:
        backup = next(s for s in problem.suppliers if s.supplier_id == backup_supplier_id)
    elif backups:
        backup = backups[0]
    else:
        backup = incumbent

    def _perturbed_problem(x_vec: NDArray[np.float64]) -> ProcurementProblemInstance:
        lt_inc = max(0.0, float(x_vec[0]))
        p_bak = max(0.0, float(x_vec[1]))
        new_sups = []
        for s in problem.suppliers:
            upd: dict[str, float] = {}
            if s.supplier_id == incumbent.supplier_id:
                upd["normal_lead_time_days"] = lt_inc
                upd["expedited_lead_time_days"] = min(s.expedited_lead_time_days, lt_inc)
            if s.supplier_id == backup.supplier_id:
                upd["unit_price"] = p_bak
            new_sups.append(s.model_copy(update=upd) if upd else s)
        return problem.model_copy(update={"suppliers": tuple(new_sups)})

    models: list[NonlinearActionModel] = []
    for idx, plan in enumerate(plans):

        def _make_cost(p: MitigationAllocationPlan) -> Callable[[NDArray[np.float64]], float]:
            def _cost(x_vec: NDArray[np.float64]) -> float:
                ev = evaluate_allocation_plan(
                    _perturbed_problem(x_vec),
                    plan_id=p.plan_id,
                    action_type=p.action_type,
                    title=p.title,
                    order_quantities_normal=p.order_quantities_normal,
                    order_quantities_expedited=p.order_quantities_expedited,
                    transfer_quantities=p.transfer_quantities,
                )
                return ev.deterministic_cost

            return _cost

        def _make_feas(p: MitigationAllocationPlan) -> Callable[[NDArray[np.float64]], float]:
            def _feas_gap(x_vec: NDArray[np.float64]) -> float:
                ev = evaluate_allocation_plan(
                    _perturbed_problem(x_vec),
                    plan_id=p.plan_id,
                    action_type=p.action_type,
                    title=p.title,
                    order_quantities_normal=p.order_quantities_normal,
                    order_quantities_expedited=p.order_quantities_expedited,
                    transfer_quantities=p.transfer_quantities,
                )
                return -1.0 if ev.feasibility_status == FeasibilityStatus.FEASIBLE else 1.0

            return _feas_gap

        models.append(
            NonlinearActionModel(
                action_id=plan.plan_id,
                cost_fn=_make_cost(plan),
                constraint_fns=((f"FEASIBILITY:{plan.plan_id}", _make_feas(plan)),),
                priority=idx,
            )
        )
    return tuple(models)

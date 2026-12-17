"""Unit-consistent mathematical optimization problem and allocation schemas."""

from enum import StrEnum

from pydantic import Field, model_validator

from backend.domain.common import VeritasModel
from backend.domain.decisions import FeasibilityStatus


class OptimalityStatus(StrEnum):
    """Explicit solver termination status (Section 13)."""

    GLOBALLY_OPTIMAL = "GLOBALLY_OPTIMAL"
    APPROXIMATELY_OPTIMAL = "APPROXIMATELY_OPTIMAL"
    INFEASIBLE = "INFEASIBLE"
    TIME_LIMIT_TERMINATED = "TIME_LIMIT_TERMINATED"


class SupplierQuote(VeritasModel):
    """Supplier procurement, expediting, capacity, and switching parameters."""

    supplier_id: str = Field(min_length=1, max_length=64)
    unit_price: float = Field(ge=0.0)
    normal_lead_time_days: float = Field(ge=0.0)
    lead_time_std_days: float = Field(default=0.0, ge=0.0)
    expedited_lead_time_days: float = Field(ge=0.0)
    expedite_unit_surcharge: float = Field(default=0.0, ge=0.0)
    shipping_cost_per_unit: float = Field(default=0.0, ge=0.0)
    switching_cost: float = Field(default=0.0, ge=0.0)
    min_order_quantity: float = Field(default=0.0, ge=0.0)
    max_capacity_units: float = Field(gt=0.0)
    reliability_score: float = Field(default=0.95, gt=0.0, le=1.0)
    is_incumbent: bool = False
    is_eligible: bool = True

    @model_validator(mode="after")
    def validate_quote(self) -> "SupplierQuote":
        if self.max_capacity_units < self.min_order_quantity:
            raise ValueError("max_capacity_units must be >= min_order_quantity")
        if self.expedited_lead_time_days > self.normal_lead_time_days:
            raise ValueError("expedited_lead_time_days must be <= normal_lead_time_days")
        return self


class WarehouseTransferOption(VeritasModel):
    """Inter-warehouse stock transfer or approved substitute inventory option."""

    warehouse_id: str = Field(min_length=1, max_length=64)
    material_id: str = Field(min_length=1, max_length=64)
    available_units: float = Field(ge=0.0)
    transfer_cost_per_unit: float = Field(ge=0.0)
    transfer_lead_time_days: float = Field(ge=0.0)
    is_substitute: bool = False


class ProcurementProblemInstance(VeritasModel):
    """Constrained procurement disruption mitigation problem in consistent units."""

    instance_id: str = Field(min_length=1, max_length=64)
    material_id: str = Field(min_length=1, max_length=64)
    required_quantity: float = Field(gt=0.0)
    on_hand_usable_units: float = Field(default=0.0, ge=0.0)
    holding_cost_per_unit_day: float = Field(default=0.1, ge=0.0)
    production_daily_capacity: float = Field(gt=0.0)
    production_disruption_cost_per_day: float = Field(default=0.0, ge=0.0)
    sales_due_date_days: float = Field(ge=0.0)
    late_penalty_per_day: float = Field(ge=0.0)
    hard_sla_deadline_days: float = Field(ge=0.0)
    unit_revenue: float = Field(default=0.0, ge=0.0)
    shortfall_penalty_per_unit: float = Field(default=5000.0, ge=0.0)
    allow_shortfall: bool = False
    budget_limit: float | None = Field(default=None, gt=0.0)
    suppliers: tuple[SupplierQuote, ...] = Field(min_length=1)
    transfers: tuple[WarehouseTransferOption, ...] = ()

    @model_validator(mode="after")
    def validate_problem(self) -> "ProcurementProblemInstance":
        if self.hard_sla_deadline_days < self.sales_due_date_days:
            raise ValueError("hard_sla_deadline_days must be >= sales_due_date_days")
        seen_sup = {s.supplier_id for s in self.suppliers}
        if len(seen_sup) != len(self.suppliers):
            raise ValueError("Duplicate supplier_id in suppliers")
        seen_wh = {t.warehouse_id for t in self.transfers}
        if len(seen_wh) != len(self.transfers):
            raise ValueError("Duplicate warehouse_id in transfers")
        return self


class MitigationAllocationPlan(VeritasModel):
    """Concrete procurement/transfer allocation evaluated deterministically."""

    plan_id: str
    action_type: str
    title: str
    order_quantities_normal: dict[str, float] = Field(default_factory=dict)
    order_quantities_expedited: dict[str, float] = Field(default_factory=dict)
    transfer_quantities: dict[str, float] = Field(default_factory=dict)
    selected_suppliers: tuple[str, ...] = ()
    expedited_suppliers: tuple[str, ...] = ()
    deterministic_cost: float = Field(ge=0.0)
    cost_breakdown: dict[str, float] = Field(default_factory=dict)
    material_ready_days: float = Field(ge=0.0)
    completion_days: float = Field(ge=0.0)
    expected_delay_days: float = Field(ge=0.0)
    shortfall_units: float = Field(default=0.0, ge=0.0)
    feasibility_status: FeasibilityStatus = FeasibilityStatus.FEASIBLE
    violated_constraints: tuple[str, ...] = ()


class OptimizationResult(VeritasModel):
    """Output of MILP or Exhaustive Oracle optimization."""

    instance_id: str
    solver_name: str
    optimality_status: OptimalityStatus
    optimal_plan: MitigationAllocationPlan | None = None
    solve_time_seconds: float = Field(ge=0.0)
    optimality_gap: float | None = Field(default=None, ge=0.0)
    notes: str = ""


def evaluate_allocation_plan(
    problem: ProcurementProblemInstance,
    *,
    plan_id: str,
    action_type: str,
    title: str,
    order_quantities_normal: dict[str, float] | None = None,
    order_quantities_expedited: dict[str, float] | None = None,
    transfer_quantities: dict[str, float] | None = None,
) -> MitigationAllocationPlan:
    """Deterministically compute exact cost breakdown and constraint feasibility."""
    q_norm = {k: float(v) for k, v in (order_quantities_normal or {}).items() if v > 1e-9}
    q_exp = {k: float(v) for k, v in (order_quantities_expedited or {}).items() if v > 1e-9}
    u_tr = {k: float(v) for k, v in (transfer_quantities or {}).items() if v > 1e-9}

    sup_map = {s.supplier_id: s for s in problem.suppliers}
    tr_map = {t.warehouse_id: t for t in problem.transfers}
    violations: list[str] = []

    procurement_cost = 0.0
    expedite_cost = 0.0
    shipping_cost = 0.0
    switching_cost = 0.0
    transfer_cost = 0.0
    arrival_times: list[float] = []
    selected_sups: list[str] = []
    expedited_sups: list[str] = []

    all_sup_ids = sorted(set(q_norm) | set(q_exp))
    total_procured = 0.0
    for sid in all_sup_ids:
        quote = sup_map.get(sid)
        if quote is None:
            violations.append(f"UNKNOWN_SUPPLIER:{sid}")
            continue
        qn = q_norm.get(sid, 0.0)
        qe = q_exp.get(sid, 0.0)
        if qn < -1e-9 or qe < -1e-9:
            violations.append(f"NEGATIVE_ORDER_QUANTITY:{sid}")
        total_s = qn + qe
        if total_s <= 1e-9:
            continue
        if not quote.is_eligible:
            violations.append(f"INELIGIBLE_SUPPLIER:{sid}")
        if total_s + 1e-6 < quote.min_order_quantity:
            violations.append(
                f"MIN_ORDER_QUANTITY:{sid}:ordered={total_s:.2f}<moq={quote.min_order_quantity:.2f}"
            )
        if total_s - 1e-6 > quote.max_capacity_units:
            violations.append(
                f"SUPPLIER_CAPACITY:{sid}:ordered={total_s:.2f}>cap={quote.max_capacity_units:.2f}"
            )
        selected_sups.append(sid)
        total_procured += total_s
        procurement_cost += quote.unit_price * total_s
        shipping_cost += quote.shipping_cost_per_unit * total_s
        if not quote.is_incumbent:
            switching_cost += quote.switching_cost
        if qn > 1e-9:
            arrival_times.append(quote.normal_lead_time_days)
        if qe > 1e-9:
            expedited_sups.append(sid)
            expedite_cost += quote.expedite_unit_surcharge * qe
            arrival_times.append(quote.expedited_lead_time_days)

    total_transferred = 0.0
    for wid in sorted(u_tr):
        tr = tr_map.get(wid)
        if tr is None:
            violations.append(f"UNKNOWN_WAREHOUSE:{wid}")
            continue
        qty_tr = u_tr[wid]
        if qty_tr - 1e-6 > tr.available_units:
            violations.append(
                f"WAREHOUSE_STOCK:{wid}:requested={qty_tr:.2f}>avail={tr.available_units:.2f}"
            )
        total_transferred += qty_tr
        transfer_cost += tr.transfer_cost_per_unit * qty_tr
        arrival_times.append(tr.transfer_lead_time_days)

    total_supply = problem.on_hand_usable_units + total_procured + total_transferred
    shortfall = max(0.0, problem.required_quantity - total_supply)
    if shortfall > 1e-6 and not problem.allow_shortfall:
        violations.append(
            f"MATERIAL_SHORTFALL:supply={total_supply:.2f}<required={problem.required_quantity:.2f}"
        )

    needs_external = (
        bool(arrival_times) and problem.required_quantity > problem.on_hand_usable_units
    )
    material_ready = max(arrival_times) if needs_external else 0.0
    prod_duration = problem.required_quantity / problem.production_daily_capacity
    completion_days = material_ready + prod_duration

    if completion_days - 1e-6 > problem.hard_sla_deadline_days:
        violations.append(
            f"HARD_SLA_DEADLINE:completion={completion_days:.2f}>limit={problem.hard_sla_deadline_days:.2f}"
        )

    cash_outlay = procurement_cost + expedite_cost + shipping_cost + transfer_cost + switching_cost
    if problem.budget_limit is not None and cash_outlay - 1e-6 > problem.budget_limit:
        violations.append(
            f"BUDGET_LIMIT:outlay={cash_outlay:.2f}>budget={problem.budget_limit:.2f}"
        )

    excess_units = max(0.0, total_supply - problem.required_quantity)
    holding_cost = problem.holding_cost_per_unit_day * (
        problem.on_hand_usable_units * material_ready + excess_units
    )
    lateness_days = max(0.0, completion_days - problem.sales_due_date_days)
    prod_disruption_cost = problem.production_disruption_cost_per_day * lateness_days
    late_penalty_cost = problem.late_penalty_per_day * lateness_days
    shortfall_cost = problem.shortfall_penalty_per_unit * shortfall

    total_cost = (
        cash_outlay + holding_cost + prod_disruption_cost + late_penalty_cost + shortfall_cost
    )
    breakdown = {
        "procurement": round(procurement_cost, 4),
        "expediting": round(expedite_cost, 4),
        "shipping": round(shipping_cost, 4),
        "transfers": round(transfer_cost, 4),
        "switching": round(switching_cost, 4),
        "holding": round(holding_cost, 4),
        "production_disruption": round(prod_disruption_cost, 4),
        "late_penalty": round(late_penalty_cost, 4),
        "shortfall": round(shortfall_cost, 4),
    }

    return MitigationAllocationPlan(
        plan_id=plan_id,
        action_type=action_type,
        title=title,
        order_quantities_normal=q_norm,
        order_quantities_expedited=q_exp,
        transfer_quantities=u_tr,
        selected_suppliers=tuple(sorted(selected_sups)),
        expedited_suppliers=tuple(sorted(expedited_sups)),
        deterministic_cost=round(total_cost, 4),
        cost_breakdown=breakdown,
        material_ready_days=round(material_ready, 4),
        completion_days=round(completion_days, 4),
        expected_delay_days=round(lateness_days, 4),
        shortfall_units=round(shortfall, 4),
        feasibility_status=(
            FeasibilityStatus.INFEASIBLE if violations else FeasibilityStatus.FEASIBLE
        ),
        violated_constraints=tuple(violations),
    )

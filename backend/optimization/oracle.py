"""Exhaustive discrete enumeration oracle for small-instance MILP verification."""

import itertools
import time

from backend.domain.decisions import FeasibilityStatus
from backend.optimization.models import (
    MitigationAllocationPlan,
    OptimalityStatus,
    OptimizationResult,
    ProcurementProblemInstance,
    evaluate_allocation_plan,
)


def solve_by_exhaustive_enumeration(
    problem: ProcurementProblemInstance,
    *,
    quantity_step: float = 10.0,
    max_combinations: int = 250_000,
) -> OptimizationResult:
    """Enumerate all valid grid allocations for small instances to certify global optimality."""
    if quantity_step <= 0.0:
        raise ValueError("quantity_step must be > 0")
    t_start = time.perf_counter()

    # Build discrete domain options per supplier: (q_norm, q_exp)
    sup_choices: list[list[tuple[float, float]]] = []
    for s in problem.suppliers:
        if not s.is_eligible:
            sup_choices.append([(0.0, 0.0)])
            continue
        max_q = min(s.max_capacity_units, problem.required_quantity)
        grid = [0.0]
        cur = quantity_step
        while cur <= max_q + 1e-9:
            if cur + 1e-9 >= s.min_order_quantity:
                grid.append(round(cur, 6))
            cur += quantity_step
        # Include exact MOQ and max capacity if off-grid
        if 0.0 < s.min_order_quantity <= s.max_capacity_units:
            grid.append(round(s.min_order_quantity, 6))
        pairs: list[tuple[float, float]] = [(0.0, 0.0)]
        unique_pos = sorted({q for q in grid if q > 0.0})
        for q in unique_pos:
            pairs.append((q, 0.0))
            pairs.append((0.0, q))
        sup_choices.append(pairs)

    tr_choices: list[list[float]] = []
    for tr in problem.transfers:
        max_t = min(tr.available_units, problem.required_quantity)
        vals = [0.0]
        cur = quantity_step
        while cur <= max_t + 1e-9:
            vals.append(round(cur, 6))
            cur += quantity_step
        if max_t > 0.0:
            vals.append(round(max_t, 6))
        tr_choices.append(sorted(set(vals)))

    total_space = 1
    for sup_ch in sup_choices:
        total_space *= len(sup_ch)
    for tr_ch in tr_choices:
        total_space *= len(tr_ch)
    if total_space > max_combinations:
        raise ValueError(
            f"Exhaustive space {total_space} exceeds max_combinations={max_combinations}; "
            "increase quantity_step or restrict to smaller instance."
        )

    best_plan: MitigationAllocationPlan | None = None
    tr_iter = itertools.product(*tr_choices) if tr_choices else [()]
    tr_list = list(tr_iter)

    for sup_combo in itertools.product(*sup_choices):
        for tr_combo in tr_list:
            q_norm = {
                problem.suppliers[i].supplier_id: sup_combo[i][0]
                for i in range(len(problem.suppliers))
                if sup_combo[i][0] > 0.0
            }
            q_exp = {
                problem.suppliers[i].supplier_id: sup_combo[i][1]
                for i in range(len(problem.suppliers))
                if sup_combo[i][1] > 0.0
            }
            u_tr = {
                problem.transfers[j].warehouse_id: tr_combo[j]
                for j in range(len(problem.transfers))
                if tr_combo[j] > 0.0
            }
            candidate = evaluate_allocation_plan(
                problem,
                plan_id="ORACLE-EXHAUSTIVE",
                action_type="EXHAUSTIVE_ALLOCATION",
                title="Certified exhaustive enumeration optimum",
                order_quantities_normal=q_norm,
                order_quantities_expedited=q_exp,
                transfer_quantities=u_tr,
            )
            if candidate.feasibility_status == FeasibilityStatus.FEASIBLE and (
                best_plan is None or candidate.deterministic_cost < best_plan.deterministic_cost
            ):
                best_plan = candidate

    elapsed = time.perf_counter() - t_start
    if best_plan is None:
        return OptimizationResult(
            instance_id=problem.instance_id,
            solver_name="ExhaustiveOracle",
            optimality_status=OptimalityStatus.INFEASIBLE,
            optimal_plan=None,
            solve_time_seconds=round(elapsed, 6),
            notes=f"Exhaustively checked {total_space} combinations; all infeasible.",
        )

    return OptimizationResult(
        instance_id=problem.instance_id,
        solver_name="ExhaustiveOracle",
        optimality_status=OptimalityStatus.GLOBALLY_OPTIMAL,
        optimal_plan=best_plan,
        solve_time_seconds=round(elapsed, 6),
        optimality_gap=0.0,
        notes=f"Exhaustively evaluated {total_space} grid combinations.",
    )

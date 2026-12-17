"""OR-Tools Mixed-Integer Linear Programming (MILP) solver for procurement mitigation."""

import time

from ortools.linear_solver import pywraplp

from backend.optimization.models import (
    OptimalityStatus,
    OptimizationResult,
    ProcurementProblemInstance,
    evaluate_allocation_plan,
)


def solve_procurement_milp(
    problem: ProcurementProblemInstance,
    *,
    time_limit_seconds: float = 10.0,
    relative_gap_tol: float = 1e-6,
    integer_quantities: bool = False,
) -> OptimizationResult:
    """Solve constrained procurement mitigation to global optimality via SCIP MILP."""
    t_start = time.perf_counter()
    solver = pywraplp.Solver.CreateSolver("SCIP")
    if solver is None:
        solver = pywraplp.Solver.CreateSolver("CBC")
    if solver is None:
        raise RuntimeError("No MILP solver backend (SCIP or CBC) available in OR-Tools")

    solver.SetTimeLimit(int(time_limit_seconds * 1000))
    inf = solver.infinity()

    # Big-M tight upper bound on material arrival day
    max_lt = max(
        [s.normal_lead_time_days for s in problem.suppliers]
        + [t.transfer_lead_time_days for t in problem.transfers]
        + [0.0]
    )
    m_time = max(1.0, max_lt + 1.0)
    prod_duration = problem.required_quantity / problem.production_daily_capacity
    net_needed = max(0.0, problem.required_quantity - problem.on_hand_usable_units)

    q_norm: dict[str, pywraplp.Variable] = {}
    q_exp: dict[str, pywraplp.Variable] = {}
    y_sel: dict[str, pywraplp.Variable] = {}
    u_norm: dict[str, pywraplp.Variable] = {}
    u_exp: dict[str, pywraplp.Variable] = {}

    for s in problem.suppliers:
        sid = s.supplier_id
        cap = s.max_capacity_units if s.is_eligible else 0.0
        if integer_quantities:
            q_norm[sid] = solver.IntVar(0.0, cap, f"qn_{sid}")
            q_exp[sid] = solver.IntVar(0.0, cap, f"qe_{sid}")
        else:
            q_norm[sid] = solver.NumVar(0.0, cap, f"qn_{sid}")
            q_exp[sid] = solver.NumVar(0.0, cap, f"qe_{sid}")
        y_sel[sid] = solver.BoolVar(f"y_{sid}")
        u_norm[sid] = solver.BoolVar(f"un_{sid}")
        u_exp[sid] = solver.BoolVar(f"ue_{sid}")

        if not s.is_eligible:
            solver.Add(y_sel[sid] == 0)
            solver.Add(u_norm[sid] == 0)
            solver.Add(u_exp[sid] == 0)
            continue

        # MOQ and capacity linking
        solver.Add(q_norm[sid] + q_exp[sid] >= s.min_order_quantity * y_sel[sid])
        solver.Add(q_norm[sid] + q_exp[sid] <= s.max_capacity_units * y_sel[sid])
        # Link active mode flags for exact lead-time arrival linearization
        solver.Add(q_norm[sid] <= s.max_capacity_units * u_norm[sid])
        solver.Add(q_exp[sid] <= s.max_capacity_units * u_exp[sid])
        solver.Add(u_norm[sid] <= y_sel[sid])
        solver.Add(u_exp[sid] <= y_sel[sid])

    u_tr: dict[str, pywraplp.Variable] = {}
    y_tr: dict[str, pywraplp.Variable] = {}
    for tr in problem.transfers:
        wid = tr.warehouse_id
        if integer_quantities:
            u_tr[wid] = solver.IntVar(0.0, tr.available_units, f"utr_{wid}")
        else:
            u_tr[wid] = solver.NumVar(0.0, tr.available_units, f"utr_{wid}")
        y_tr[wid] = solver.BoolVar(f"ytr_{wid}")
        solver.Add(u_tr[wid] <= tr.available_units * y_tr[wid])

    shortfall_var = solver.NumVar(
        0.0,
        problem.required_quantity if problem.allow_shortfall else 0.0,
        "shortfall",
    )
    excess_var = solver.NumVar(0.0, inf, "excess")
    t_mat = solver.NumVar(0.0, m_time, "t_mat")
    lateness = solver.NumVar(0.0, inf, "lateness")

    # Demand balance & excess inventory linearization
    total_inbound = solver.Sum(
        [q_norm[s.supplier_id] + q_exp[s.supplier_id] for s in problem.suppliers]
        + [u_tr[t.warehouse_id] for t in problem.transfers]
    )
    solver.Add(
        problem.on_hand_usable_units + total_inbound + shortfall_var >= problem.required_quantity
    )
    solver.Add(
        excess_var >= problem.on_hand_usable_units + total_inbound - problem.required_quantity
    )

    # Material readiness arrival time (0 if on-hand inventory already covers demand)
    if net_needed > 1e-9:
        for s in problem.suppliers:
            sid = s.supplier_id
            solver.Add(t_mat >= s.normal_lead_time_days * u_norm[sid])
            solver.Add(t_mat >= s.expedited_lead_time_days * u_exp[sid])
        for tr in problem.transfers:
            solver.Add(t_mat >= tr.transfer_lead_time_days * y_tr[tr.warehouse_id])
    else:
        solver.Add(t_mat == 0.0)

    # Production completion & SLA deadline constraints
    solver.Add(lateness >= t_mat + prod_duration - problem.sales_due_date_days)
    solver.Add(t_mat + prod_duration <= problem.hard_sla_deadline_days)

    # Cash outlay expression & optional budget limit
    cash_terms = []
    for s in problem.suppliers:
        sid = s.supplier_id
        cash_terms.append((s.unit_price + s.shipping_cost_per_unit) * q_norm[sid])
        cash_terms.append(
            (s.unit_price + s.expedite_unit_surcharge + s.shipping_cost_per_unit) * q_exp[sid]
        )
        if not s.is_incumbent and s.switching_cost > 0.0:
            cash_terms.append(s.switching_cost * y_sel[sid])
    for tr in problem.transfers:
        cash_terms.append(tr.transfer_cost_per_unit * u_tr[tr.warehouse_id])

    cash_outlay = solver.Sum(cash_terms)
    if problem.budget_limit is not None:
        solver.Add(cash_outlay <= problem.budget_limit)

    holding_cost = problem.holding_cost_per_unit_day * (
        problem.on_hand_usable_units * t_mat + excess_var
    )
    penalty_cost = (
        problem.production_disruption_cost_per_day + problem.late_penalty_per_day
    ) * lateness + problem.shortfall_penalty_per_unit * shortfall_var

    solver.Minimize(cash_outlay + holding_cost + penalty_cost)

    params = pywraplp.MPSolverParameters()
    params.SetDoubleParam(pywraplp.MPSolverParameters.RELATIVE_MIP_GAP, relative_gap_tol)
    status_code = solver.Solve(params)
    elapsed = time.perf_counter() - t_start

    if status_code == pywraplp.Solver.INFEASIBLE:
        return OptimizationResult(
            instance_id=problem.instance_id,
            solver_name=f"OR-Tools/{solver.SolverVersion()}",
            optimality_status=OptimalityStatus.INFEASIBLE,
            optimal_plan=None,
            solve_time_seconds=round(elapsed, 6),
            notes="No allocation satisfies all capacity, MOQ, budget, and hard SLA constraints.",
        )

    if status_code not in (pywraplp.Solver.OPTIMAL, pywraplp.Solver.FEASIBLE):
        return OptimizationResult(
            instance_id=problem.instance_id,
            solver_name=f"OR-Tools/{solver.SolverVersion()}",
            optimality_status=OptimalityStatus.TIME_LIMIT_TERMINATED,
            optimal_plan=None,
            solve_time_seconds=round(elapsed, 6),
            notes=f"Solver terminated with OR-Tools status code {status_code}.",
        )

    opt_status = (
        OptimalityStatus.GLOBALLY_OPTIMAL
        if status_code == pywraplp.Solver.OPTIMAL
        else OptimalityStatus.APPROXIMATELY_OPTIMAL
    )

    qn_vals = {
        s.supplier_id: float(q_norm[s.supplier_id].solution_value())
        for s in problem.suppliers
        if q_norm[s.supplier_id].solution_value() > 1e-6
    }
    qe_vals = {
        s.supplier_id: float(q_exp[s.supplier_id].solution_value())
        for s in problem.suppliers
        if q_exp[s.supplier_id].solution_value() > 1e-6
    }
    utr_vals = {
        tr.warehouse_id: float(u_tr[tr.warehouse_id].solution_value())
        for tr in problem.transfers
        if u_tr[tr.warehouse_id].solution_value() > 1e-6
    }

    plan = evaluate_allocation_plan(
        problem,
        plan_id="MILP-OPTIMAL",
        action_type="MILP_ALLOCATION",
        title="Constrained MILP optimal procurement and transfer allocation",
        order_quantities_normal=qn_vals,
        order_quantities_expedited=qe_vals,
        transfer_quantities=utr_vals,
    )
    best_bound = solver.Objective().BestBound()
    obj_val = solver.Objective().Value()
    gap = (
        abs(obj_val - best_bound) / max(1.0, abs(obj_val))
        if status_code == pywraplp.Solver.OPTIMAL
        else None
    )
    if gap is not None and gap < 1e-9:
        gap = 0.0

    return OptimizationResult(
        instance_id=problem.instance_id,
        solver_name=f"OR-Tools/{solver.SolverVersion()}",
        optimality_status=opt_status,
        optimal_plan=plan,
        solve_time_seconds=round(elapsed, 6),
        optimality_gap=gap,
        notes=(
            f"MILP objective={obj_val:.4f}, verified evaluator cost={plan.deterministic_cost:.4f}"
        ),
    )

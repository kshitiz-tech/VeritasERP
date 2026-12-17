"""Unit tests verifying MILP optimization against exhaustive enumeration and constraints."""

import pytest
from backend.domain.decisions import FeasibilityStatus
from backend.optimization import (
    OptimalityStatus,
    ProcurementProblemInstance,
    SupplierQuote,
    WarehouseTransferOption,
    evaluate_allocation_plan,
    generate_candidate_actions,
    plan_to_business_action,
    solve_by_exhaustive_enumeration,
    solve_procurement_milp,
    summarize_feasible_and_rejected,
)


def _small_exact_instance() -> ProcurementProblemInstance:
    # Net needed = 100 - 20 = 80 units; grid step 20 hits all splits cleanly
    return ProcurementProblemInstance(
        instance_id="OPT-SMALL-01",
        material_id="MAT-VALVE-01",
        required_quantity=100.0,
        on_hand_usable_units=20.0,
        holding_cost_per_unit_day=0.2,
        production_daily_capacity=50.0,  # 2.0 days processing
        production_disruption_cost_per_day=200.0,
        sales_due_date_days=8.0,
        late_penalty_per_day=1000.0,
        hard_sla_deadline_days=14.0,
        suppliers=(
            SupplierQuote(
                supplier_id="SUP-1",
                unit_price=50.0,
                normal_lead_time_days=11.0,  # 11+2=13 <= 14 hard SLA, 5d late ($6000 penalty)
                expedited_lead_time_days=5.0,  # 5+2=7 <= 8 due (0 late)
                expedite_unit_surcharge=25.0,
                shipping_cost_per_unit=2.0,
                switching_cost=0.0,
                min_order_quantity=20.0,
                max_capacity_units=100.0,
                is_incumbent=True,
            ),
            SupplierQuote(
                supplier_id="SUP-2",
                unit_price=56.0,
                normal_lead_time_days=6.0,  # 6+2=8 <= 8 due (0 late)
                expedited_lead_time_days=4.0,
                expedite_unit_surcharge=20.0,
                shipping_cost_per_unit=2.0,
                switching_cost=600.0,
                min_order_quantity=40.0,
                max_capacity_units=100.0,
                is_incumbent=False,
            ),
        ),
        transfers=(
            WarehouseTransferOption(
                warehouse_id="WH-2",
                material_id="MAT-VALVE-01",
                available_units=20.0,
                transfer_cost_per_unit=12.0,
                transfer_lead_time_days=1.0,
            ),
        ),
    )


@pytest.mark.unit
def test_milp_matches_exhaustive_enumeration_oracle_zero_gap() -> None:
    prob = _small_exact_instance()
    oracle = solve_by_exhaustive_enumeration(prob, quantity_step=20.0)
    milp = solve_procurement_milp(prob, integer_quantities=True)

    assert oracle.optimality_status == OptimalityStatus.GLOBALLY_OPTIMAL
    assert milp.optimality_status == OptimalityStatus.GLOBALLY_OPTIMAL
    assert oracle.optimal_plan is not None
    assert milp.optimal_plan is not None
    assert milp.optimality_gap == pytest.approx(0.0, abs=1e-6)
    assert milp.optimal_plan.deterministic_cost == pytest.approx(
        oracle.optimal_plan.deterministic_cost, abs=1e-4
    )
    assert milp.optimal_plan.feasibility_status == FeasibilityStatus.FEASIBLE


@pytest.mark.unit
def test_candidate_actions_reject_infeasible_strategies_explicitly() -> None:
    # Tighten hard SLA and budget so slow/expensive options violate constraints explicitly
    prob = ProcurementProblemInstance(
        instance_id="OPT-INFEAS-CHECK",
        material_id="MAT-VALVE-01",
        required_quantity=200.0,
        on_hand_usable_units=50.0,
        production_daily_capacity=100.0,
        sales_due_date_days=10.0,
        late_penalty_per_day=1200.0,
        hard_sla_deadline_days=13.0,
        budget_limit=12000.0,
        suppliers=(
            SupplierQuote(
                supplier_id="SUP-1",
                unit_price=50.0,
                normal_lead_time_days=15.0,  # 15+2=17 > 13 hard SLA -> WAIT infeasible!
                expedited_lead_time_days=6.0,
                expedite_unit_surcharge=15.0,
                shipping_cost_per_unit=2.0,
                min_order_quantity=20.0,
                max_capacity_units=200.0,
                is_incumbent=True,
            ),
            SupplierQuote(
                supplier_id="SUP-2",
                unit_price=80.0,
                normal_lead_time_days=6.0,
                expedited_lead_time_days=4.0,
                expedite_unit_surcharge=20.0,
                switching_cost=2000.0,  # 150*80 + 2000 = 14000 > 12000 budget!
                min_order_quantity=50.0,
                max_capacity_units=200.0,
                is_incumbent=False,
            ),
        ),
    )

    plans = generate_candidate_actions(prob)
    feasible, infeasible = summarize_feasible_and_rejected(plans)
    assert [p.plan_id for p in feasible] == ["ACT-EXPEDITE"]
    infeas_map = {p.plan_id: p for p in infeasible}
    assert any("HARD_SLA_DEADLINE" in c for c in infeas_map["ACT-WAIT"].violated_constraints)
    assert any("BUDGET_LIMIT" in c for c in infeas_map["ACT-SWITCH-SUP-2"].violated_constraints)

    # Below-MOQ allocation explicitly rejected
    sub_moq = evaluate_allocation_plan(
        prob,
        plan_id="ACT-SUB-MOQ",
        action_type="SPLIT",
        title="Invalid sub-MOQ test",
        order_quantities_normal={"SUP-2": 30.0},
        order_quantities_expedited={"SUP-1": 120.0},
    )
    assert sub_moq.feasibility_status == FeasibilityStatus.INFEASIBLE
    assert any("MIN_ORDER_QUANTITY" in c for c in sub_moq.violated_constraints)

    # Domain conversion preserves constraints and cost
    b_action = plan_to_business_action(sub_moq, material_id=prob.material_id)
    assert b_action.feasibility_status == FeasibilityStatus.INFEASIBLE
    assert b_action.violated_constraints == sub_moq.violated_constraints


@pytest.mark.unit
def test_milp_reports_infeasible_when_no_feasible_solution_exists() -> None:
    prob = ProcurementProblemInstance(
        instance_id="OPT-IMPOSSIBLE",
        material_id="MAT-X",
        required_quantity=500.0,
        on_hand_usable_units=0.0,
        production_daily_capacity=100.0,
        sales_due_date_days=5.0,
        late_penalty_per_day=500.0,
        hard_sla_deadline_days=10.0,
        suppliers=(
            SupplierQuote(
                supplier_id="SUP-CAP",
                unit_price=10.0,
                normal_lead_time_days=4.0,
                expedited_lead_time_days=3.0,
                min_order_quantity=10.0,
                max_capacity_units=100.0,  # Insufficient capacity for 500 units
                is_incumbent=True,
            ),
        ),
    )
    res = solve_procurement_milp(prob)
    assert res.optimality_status == OptimalityStatus.INFEASIBLE
    assert res.optimal_plan is None

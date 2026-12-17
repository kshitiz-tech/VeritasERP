"""Unit tests for SimPy discrete-event simulator and Common Random Numbers variance reduction."""

import numpy as np
import pytest
from backend.optimization import (
    ProcurementProblemInstance,
    SupplierQuote,
    WarehouseTransferOption,
    generate_candidate_actions,
    summarize_feasible_and_rejected,
)
from backend.simulation.des import SupplyChainSimulator


def _sample_problem() -> ProcurementProblemInstance:
    return ProcurementProblemInstance(
        instance_id="DES-TEST-01",
        material_id="MAT-VALVE-01",
        required_quantity=200.0,
        on_hand_usable_units=80.0,
        holding_cost_per_unit_day=0.1,
        production_daily_capacity=100.0,
        production_disruption_cost_per_day=300.0,
        sales_due_date_days=10.0,
        late_penalty_per_day=1200.0,
        hard_sla_deadline_days=25.0,
        unit_revenue=600.0,
        suppliers=(
            SupplierQuote(
                supplier_id="SUP-PRIMARY",
                unit_price=50.0,
                normal_lead_time_days=13.0,
                lead_time_std_days=2.5,
                expedited_lead_time_days=6.0,
                expedite_unit_surcharge=14.0,
                shipping_cost_per_unit=2.0,
                switching_cost=0.0,
                min_order_quantity=20.0,
                max_capacity_units=300.0,
                reliability_score=0.90,
                is_incumbent=True,
            ),
            SupplierQuote(
                supplier_id="SUP-BACKUP",
                unit_price=64.0,
                normal_lead_time_days=7.0,
                lead_time_std_days=1.2,
                expedited_lead_time_days=4.0,
                expedite_unit_surcharge=18.0,
                shipping_cost_per_unit=3.0,
                switching_cost=1500.0,
                min_order_quantity=40.0,
                max_capacity_units=250.0,
                reliability_score=0.96,
                is_incumbent=False,
            ),
        ),
        transfers=(
            WarehouseTransferOption(
                warehouse_id="WH-EAST",
                material_id="MAT-VALVE-01",
                available_units=40.0,
                transfer_cost_per_unit=10.0,
                transfer_lead_time_days=1.5,
            ),
        ),
    )


@pytest.mark.unit
def test_simpy_des_reproducibility_and_risk_metrics() -> None:
    prob = _sample_problem()
    plans = generate_candidate_actions(prob)
    feasible, _ = summarize_feasible_and_rejected(plans)
    assert len(feasible) >= 3

    sim_a = SupplyChainSimulator(seed=42).evaluate_actions(prob, feasible, num_replications=100)
    sim_b = SupplyChainSimulator(seed=42).evaluate_actions(prob, feasible, num_replications=100)
    assert sim_a == sim_b

    for metric in sim_a:
        assert metric.is_realized_outcome is False
        assert metric.estimation_method == "SIMPY_MONTE_CARLO_CRN"
        assert metric.cost_ci_95_low <= metric.expected_total_cost <= metric.cost_ci_95_high
        assert metric.cvar_95_cost >= metric.expected_total_cost - 1e-6
        assert 0.0 <= metric.stockout_probability <= 1.0
        assert 0.0 <= metric.sla_miss_probability <= 1.0
        assert 0.0 <= metric.resource_utilization <= 1.0

    by_id = {m.plan_id: m for m in sim_a}
    # Waiting (13d lead time + 2d prod = 15d > 10d due) should have high SLA miss probability
    assert by_id["ACT-WAIT"].sla_miss_probability > by_id["ACT-EXPEDITE"].sla_miss_probability


@pytest.mark.unit
def test_common_random_numbers_reduces_pairwise_cost_difference_variance() -> None:
    prob = _sample_problem()
    plans = generate_candidate_actions(prob)
    by_id = {p.plan_id: p for p in plans}
    pair = (by_id["ACT-EXPEDITE"], by_id["ACT-SWITCH-SUP-BACKUP"])

    crn_diffs = []
    ind_diffs = []
    for trial in range(15):
        s_crn = SupplyChainSimulator(seed=100 + trial).evaluate_actions(
            prob, pair, num_replications=40, use_crn=True
        )
        s_ind = SupplyChainSimulator(seed=100 + trial).evaluate_actions(
            prob, pair, num_replications=40, use_crn=False
        )
        crn_diffs.append(s_crn[0].expected_total_cost - s_crn[1].expected_total_cost)
        ind_diffs.append(s_ind[0].expected_total_cost - s_ind[1].expected_total_cost)

    assert float(np.var(crn_diffs, ddof=1)) < float(np.var(ind_diffs, ddof=1))

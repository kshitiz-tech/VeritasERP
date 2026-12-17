"""SimPy discrete-event simulation engine with Common Random Numbers (CRN)."""

import math
from collections.abc import Generator
from dataclasses import dataclass
from typing import Any

import numpy as np
import simpy

from backend.domain.common import VeritasModel
from backend.optimization.models import (
    MitigationAllocationPlan,
    ProcurementProblemInstance,
)


class SimulationMetrics(VeritasModel):
    """Monte Carlo summary metrics for a candidate action (explicitly estimated, not realized)."""

    plan_id: str
    action_type: str
    num_replications: int
    seed: int
    use_common_random_numbers: bool
    expected_total_cost: float
    cost_variance: float
    cost_std: float
    cost_ci_95_low: float
    cost_ci_95_high: float
    expected_delivery_delay_days: float
    stockout_probability: float
    sla_miss_probability: float
    expected_revenue_impact: float
    cvar_95_cost: float
    resource_utilization: float
    is_realized_outcome: bool = False
    estimation_method: str = "SIMPY_MONTE_CARLO"
    assumptions: tuple[str, ...] = ()


@dataclass(frozen=True)
class _ReplicationShocks:
    """Paired stochastic shocks shared across actions in CRN mode."""

    supplier_lead_times_normal: dict[str, float]
    supplier_lead_times_expedited: dict[str, float]
    transfer_lead_times: dict[str, float]
    demand_multiplier: float
    facility_speed_multiplier: float


def _sample_shocks(
    problem: ProcurementProblemInstance,
    rng: np.random.Generator,
    *,
    demand_cv: float,
    facility_cv: float,
) -> _ReplicationShocks:
    lt_norm: dict[str, float] = {}
    lt_exp: dict[str, float] = {}
    for s in problem.suppliers:
        jitter = float(rng.normal(0.0, s.lead_time_std_days)) if s.lead_time_std_days > 0 else 0.0
        # Reliability shock: with probability (1 - reliability_score), add 2-4 day slip
        reliability_slip = (
            float(rng.uniform(2.0, 4.0)) if float(rng.random()) > s.reliability_score else 0.0
        )
        lt_norm[s.supplier_id] = max(0.25, s.normal_lead_time_days + jitter + reliability_slip)
        lt_exp[s.supplier_id] = max(
            0.25, s.expedited_lead_time_days + 0.5 * jitter + 0.5 * reliability_slip
        )

    tr_times: dict[str, float] = {}
    for t in problem.transfers:
        tr_jitter = float(rng.normal(0.0, 0.25)) if t.transfer_lead_time_days > 0 else 0.0
        tr_times[t.warehouse_id] = max(0.1, t.transfer_lead_time_days + tr_jitter)

    demand_mult = max(0.5, float(rng.normal(1.0, demand_cv))) if demand_cv > 0 else 1.0
    fac_mult = max(0.5, float(rng.normal(1.0, facility_cv))) if facility_cv > 0 else 1.0
    return _ReplicationShocks(
        supplier_lead_times_normal=lt_norm,
        supplier_lead_times_expedited=lt_exp,
        transfer_lead_times=tr_times,
        demand_multiplier=demand_mult,
        facility_speed_multiplier=fac_mult,
    )


def _run_single_simpy_replication(
    problem: ProcurementProblemInstance,
    plan: MitigationAllocationPlan,
    shocks: _ReplicationShocks,
) -> tuple[float, float, bool, bool, float, float]:
    """Execute one discrete-event SimPy replication returning cost and operational KPIs."""
    env = simpy.Environment()
    inv_container = simpy.Container(env, capacity=1e9, init=problem.on_hand_usable_units)
    facility_res = simpy.Resource(env, capacity=1)

    realized_demand = problem.required_quantity * shocks.demand_multiplier
    metrics: dict[str, float | bool] = {
        "stockout": False,
        "completion_day": 0.0,
        "busy_time": 0.0,
        "material_ready_day": 0.0,
    }

    def _inbound_arrival(delay_days: float, qty: float) -> Generator[simpy.Event, Any, Any]:
        yield env.timeout(delay_days)
        if qty > 0.0:
            yield inv_container.put(qty)

    def _production_job() -> Generator[simpy.Event, Any, Any]:
        with facility_res.request() as req:
            yield req
            if inv_container.level < realized_demand:
                metrics["stockout"] = True
                yield inv_container.get(realized_demand)
            else:
                yield inv_container.get(realized_demand)
            metrics["material_ready_day"] = float(env.now)
            eff_cap = problem.production_daily_capacity * shocks.facility_speed_multiplier
            proc_time = realized_demand / max(1e-6, eff_cap)
            metrics["busy_time"] = proc_time
            yield env.timeout(proc_time)
            metrics["completion_day"] = float(env.now)

    # Schedule warehouse transfers and supplier arrivals
    for wid, qty in plan.transfer_quantities.items():
        if qty > 0.0:
            env.process(_inbound_arrival(shocks.transfer_lead_times[wid], qty))
    for sid, qty in plan.order_quantities_normal.items():
        if qty > 0.0:
            env.process(_inbound_arrival(shocks.supplier_lead_times_normal[sid], qty))
    for sid, qty in plan.order_quantities_expedited.items():
        if qty > 0.0:
            env.process(_inbound_arrival(shocks.supplier_lead_times_expedited[sid], qty))

    total_available = (
        problem.on_hand_usable_units
        + sum(plan.transfer_quantities.values())
        + sum(plan.order_quantities_normal.values())
        + sum(plan.order_quantities_expedited.values())
    )
    horizon_cap = max(60.0, problem.hard_sla_deadline_days * 2.5)

    if total_available + 1e-6 < realized_demand:
        # Unmet demand causes guaranteed stockout and shortfall penalty
        metrics["stockout"] = True
        shortfall = realized_demand - total_available
        completion = horizon_cap
        material_ready = horizon_cap
        busy_time = total_available / max(1e-6, problem.production_daily_capacity)
    else:
        env.process(_production_job())
        env.run(until=horizon_cap)
        shortfall = 0.0
        completion = float(metrics["completion_day"])
        material_ready = float(metrics["material_ready_day"])
        busy_time = float(metrics["busy_time"])

    sup_map = {s.supplier_id: s for s in problem.suppliers}
    tr_map = {t.warehouse_id: t for t in problem.transfers}

    fixed_and_variable_spend = 0.0
    for sid in plan.selected_suppliers:
        quote = sup_map[sid]
        qn = plan.order_quantities_normal.get(sid, 0.0)
        qe = plan.order_quantities_expedited.get(sid, 0.0)
        fixed_and_variable_spend += (quote.unit_price + quote.shipping_cost_per_unit) * (qn + qe)
        fixed_and_variable_spend += quote.expedite_unit_surcharge * qe
        if not quote.is_incumbent:
            fixed_and_variable_spend += quote.switching_cost
    for wid, qty_tr in plan.transfer_quantities.items():
        fixed_and_variable_spend += tr_map[wid].transfer_cost_per_unit * qty_tr

    excess = max(0.0, total_available - realized_demand)
    holding = problem.holding_cost_per_unit_day * (
        problem.on_hand_usable_units * material_ready + excess
    )
    delay = max(0.0, completion - problem.sales_due_date_days)
    sla_missed = completion > problem.sales_due_date_days + 1e-6
    penalties = (
        problem.production_disruption_cost_per_day + problem.late_penalty_per_day
    ) * delay + problem.shortfall_penalty_per_unit * shortfall
    total_cost = fixed_and_variable_spend + holding + penalties
    utilization = min(1.0, busy_time / max(1e-6, completion if completion > 0 else 1.0))
    revenue_loss = problem.unit_revenue * shortfall + problem.late_penalty_per_day * delay
    return (
        total_cost,
        delay,
        bool(metrics["stockout"]),
        sla_missed,
        revenue_loss,
        utilization,
    )


class SupplyChainSimulator:
    """Monte Carlo discrete-event simulator comparing mitigation actions with optional CRN."""

    def __init__(
        self,
        *,
        seed: int = 42,
        demand_cv: float = 0.05,
        facility_cv: float = 0.03,
    ) -> None:
        self._seed = seed
        self._demand_cv = demand_cv
        self._facility_cv = facility_cv

    def evaluate_actions(
        self,
        problem: ProcurementProblemInstance,
        plans: list[MitigationAllocationPlan] | tuple[MitigationAllocationPlan, ...],
        *,
        num_replications: int = 300,
        use_crn: bool = True,
    ) -> list[SimulationMetrics]:
        """Simulate multiple candidate plans under paired CRN shocks (or independent draws)."""
        if num_replications < 2:
            raise ValueError("num_replications must be >= 2")

        root_rng = np.random.default_rng(self._seed)
        shared_shocks: list[_ReplicationShocks] | None = None
        if use_crn:
            shared_shocks = [
                _sample_shocks(
                    problem,
                    root_rng,
                    demand_cv=self._demand_cv,
                    facility_cv=self._facility_cv,
                )
                for _ in range(num_replications)
            ]

        results: list[SimulationMetrics] = []
        for idx, plan in enumerate(plans):
            if use_crn and shared_shocks is not None:
                shocks_seq = shared_shocks
            else:
                plan_rng = np.random.default_rng(self._seed + 1009 * (idx + 1))
                shocks_seq = [
                    _sample_shocks(
                        problem,
                        plan_rng,
                        demand_cv=self._demand_cv,
                        facility_cv=self._facility_cv,
                    )
                    for _ in range(num_replications)
                ]

            costs = np.empty(num_replications, dtype=np.float64)
            delays = np.empty(num_replications, dtype=np.float64)
            stockouts = 0
            sla_misses = 0
            rev_impacts = np.empty(num_replications, dtype=np.float64)
            utils = np.empty(num_replications, dtype=np.float64)

            for r, shock in enumerate(shocks_seq):
                c, d, stk, miss, rev, util = _run_single_simpy_replication(problem, plan, shock)
                costs[r] = c
                delays[r] = d
                stockouts += int(stk)
                sla_misses += int(miss)
                rev_impacts[r] = rev
                utils[r] = util

            mean_cost = float(np.mean(costs))
            var_cost = float(np.var(costs, ddof=1))
            std_cost = math.sqrt(var_cost)
            se_cost = std_cost / math.sqrt(num_replications)
            ci_low = mean_cost - 1.96 * se_cost
            ci_high = mean_cost + 1.96 * se_cost

            # Empirical CVaR_0.95: average of worst 5% simulated costs
            tail_count = max(1, math.ceil(0.05 * num_replications))
            worst_costs = np.sort(costs)[-tail_count:]
            cvar_95 = float(np.mean(worst_costs))

            results.append(
                SimulationMetrics(
                    plan_id=plan.plan_id,
                    action_type=plan.action_type,
                    num_replications=num_replications,
                    seed=self._seed,
                    use_common_random_numbers=use_crn,
                    expected_total_cost=round(mean_cost, 4),
                    cost_variance=round(var_cost, 4),
                    cost_std=round(std_cost, 4),
                    cost_ci_95_low=round(ci_low, 4),
                    cost_ci_95_high=round(ci_high, 4),
                    expected_delivery_delay_days=round(float(np.mean(delays)), 4),
                    stockout_probability=round(stockouts / num_replications, 6),
                    sla_miss_probability=round(sla_misses / num_replications, 6),
                    expected_revenue_impact=round(float(np.mean(rev_impacts)), 4),
                    cvar_95_cost=round(cvar_95, 4),
                    resource_utilization=round(float(np.mean(utils)), 4),
                    is_realized_outcome=False,
                    estimation_method=(
                        "SIMPY_MONTE_CARLO_CRN" if use_crn else "SIMPY_MONTE_CARLO_IND"
                    ),
                    assumptions=(
                        f"demand_cv={self._demand_cv}",
                        f"facility_cv={self._facility_cv}",
                        "Truncated normal lead-time jitter + reliability slip shocks",
                    ),
                )
            )
        return results

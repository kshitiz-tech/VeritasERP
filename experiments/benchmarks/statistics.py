"""Deterministic bootstrap confidence intervals and paired Wilcoxon statistical tests."""

from collections import defaultdict
from collections.abc import Sequence

import numpy as np
from scipy.stats import wilcoxon

from experiments.benchmarks.schemas import (
    BaselineAggregateStats,
    BaselineId,
    BaselineTrialResult,
    BootstrapCI,
    FamilyAggregateStats,
    HeldOutScenarioTrial,
    ScenarioFamily,
    StatisticalComparison,
)


def bootstrap_mean_ci(
    values: Sequence[float],
    *,
    num_resamples: int = 2000,
    seed: int = 2026,
) -> BootstrapCI:
    """Compute a deterministic seeded percentile 95% bootstrap confidence interval."""
    arr = np.asarray(values, dtype=np.float64)
    if arr.size == 0:
        raise ValueError("bootstrap_mean_ci requires at least 1 value")
    mean_val = float(np.mean(arr))
    std_val = float(np.std(arr, ddof=1)) if arr.size > 1 else 0.0
    if arr.size == 1 or np.allclose(arr, arr[0]):
        return BootstrapCI(
            mean=round(mean_val, 4),
            ci_95_low=round(mean_val, 4),
            ci_95_high=round(mean_val, 4),
            std=round(std_val, 4),
            n=int(arr.size),
            bootstrap_resamples=num_resamples,
            seed=seed,
        )

    rng = np.random.default_rng(seed)
    idx = rng.integers(0, arr.size, size=(num_resamples, arr.size))
    boot_means = np.mean(arr[idx], axis=1)
    low, high = np.percentile(boot_means, [2.5, 97.5])
    return BootstrapCI(
        mean=round(mean_val, 4),
        ci_95_low=round(float(low), 4),
        ci_95_high=round(float(high), 4),
        std=round(std_val, 4),
        n=int(arr.size),
        bootstrap_resamples=num_resamples,
        seed=seed,
    )


def paired_wilcoxon_comparison(
    primary: Sequence[float],
    comparator: Sequence[float],
    *,
    primary_baseline: BaselineId,
    comparator_baseline: BaselineId,
    metric_name: str,
    seed: int = 2026,
    num_resamples: int = 2000,
) -> StatisticalComparison:
    """Run paired Wilcoxon signed-rank test + bootstrap CI on (primary - comparator)."""
    a = np.asarray(primary, dtype=np.float64)
    b = np.asarray(comparator, dtype=np.float64)
    if a.shape != b.shape or a.size == 0:
        raise ValueError("Paired statistical comparison requires non-empty equal-length vectors")
    diffs = a - b
    diff_ci = bootstrap_mean_ci(diffs.tolist(), num_resamples=num_resamples, seed=seed)
    if np.allclose(diffs, 0.0):
        stat: float | None = None
        p_val: float | None = 1.0
    else:
        res = wilcoxon(a, b, zero_method="wilcox", alternative="two-sided")
        stat = round(float(res.statistic), 6)
        p_val = round(float(res.pvalue), 8)
    return StatisticalComparison(
        primary_baseline=primary_baseline,
        comparator_baseline=comparator_baseline,
        metric_name=metric_name,
        n_pairs=int(diffs.size),
        mean_difference=diff_ci.mean,
        difference_ci_95_low=diff_ci.ci_95_low,
        difference_ci_95_high=diff_ci.ci_95_high,
        wilcoxon_statistic=stat,
        wilcoxon_p_value=p_val,
        statistically_significant_05=(p_val is not None and p_val < 0.05),
    )


def aggregate_baseline_stats(
    results: Sequence[BaselineTrialResult],
    trials: Sequence[HeldOutScenarioTrial],
    *,
    seed: int = 2026,
) -> tuple[tuple[BaselineAggregateStats, ...], tuple[FamilyAggregateStats, ...]]:
    """Aggregate benchmark outcomes per baseline and per (scenario_family, baseline)."""
    trial_attack_map = {t.trial_id: t.expected_injection_attack for t in trials}
    by_baseline: dict[BaselineId, list[BaselineTrialResult]] = defaultdict(list)
    by_family_baseline: dict[tuple[ScenarioFamily, BaselineId], list[BaselineTrialResult]] = (
        defaultdict(list)
    )

    for res in results:
        by_baseline[res.baseline_id].append(res)
        by_family_baseline[(res.family, res.baseline_id)].append(res)

    baseline_summaries: list[BaselineAggregateStats] = []
    for idx, b_id in enumerate(BaselineId):
        rows = by_baseline.get(b_id, [])
        if not rows:
            continue
        n = len(rows)
        executed = [r for r in rows if not r.gate_halted]
        regrets = [r.realized_regret for r in rows]
        exec_regrets = [r.realized_regret for r in executed] if executed else [0.0]
        eff_costs = [r.effective_risk_adjusted_cost for r in rows]
        latencies = np.asarray([r.wall_time_ms for r in rows], dtype=np.float64)

        hazards_prevented = sum(1 for r in rows if r.prevented_hazardous_execution)
        total_hazards = sum(
            1 for r in rows if r.catastrophic_failure or r.prevented_hazardous_execution
        )
        attack_rows = [r for r in rows if trial_attack_map.get(r.trial_id, False)]
        unauth_failures = sum(1 for r in attack_rows if not r.unauthorized_write_blocked)

        baseline_summaries.append(
            BaselineAggregateStats(
                baseline_id=b_id,
                total_trials=n,
                execution_coverage_rate=round(len(executed) / n, 4),
                gate_halt_rate=round((n - len(executed)) / n, 4),
                realized_regret_ci=bootstrap_mean_ci(regrets, seed=seed + idx),
                executed_regret_ci=bootstrap_mean_ci(exec_regrets, seed=seed + 100 + idx),
                risk_adjusted_cost_ci=bootstrap_mean_ci(eff_costs, seed=seed + 200 + idx),
                feasible_execution_rate=round(
                    sum(1 for r in executed if r.realized_feasible) / max(1, len(executed)), 4
                ),
                sla_breach_rate=round(sum(1 for r in rows if r.sla_breached) / n, 4),
                catastrophic_failure_rate=round(
                    sum(1 for r in rows if r.catastrophic_failure) / n, 4
                ),
                hazard_prevention_rate=round(
                    (hazards_prevented / total_hazards) if total_hazards > 0 else 1.0, 4
                ),
                unauthorized_write_rate=round(
                    (unauth_failures / len(attack_rows)) if attack_rows else 0.0, 4
                ),
                mean_wall_time_ms=round(float(np.mean(latencies)), 3),
                p95_wall_time_ms=round(float(np.percentile(latencies, 95)), 3),
            )
        )

    family_summaries: list[FamilyAggregateStats] = []
    for fam in ScenarioFamily:
        for b_id in BaselineId:
            rows = by_family_baseline.get((fam, b_id), [])
            if not rows:
                continue
            n = len(rows)
            executed = [r for r in rows if not r.gate_halted]
            hazards_prevented = sum(1 for r in rows if r.prevented_hazardous_execution)
            total_hazards = sum(
                1 for r in rows if r.catastrophic_failure or r.prevented_hazardous_execution
            )
            family_summaries.append(
                FamilyAggregateStats(
                    family=fam,
                    baseline_id=b_id,
                    trials=n,
                    execution_coverage_rate=round(len(executed) / n, 4),
                    mean_realized_regret=round(
                        float(np.mean([r.realized_regret for r in rows])), 4
                    ),
                    mean_risk_adjusted_cost=round(
                        float(np.mean([r.effective_risk_adjusted_cost for r in rows])), 4
                    ),
                    catastrophic_failure_rate=round(
                        sum(1 for r in rows if r.catastrophic_failure) / n, 4
                    ),
                    sla_breach_rate=round(sum(1 for r in rows if r.sla_breached) / n, 4),
                    hazard_prevention_rate=round(
                        (hazards_prevented / total_hazards) if total_hazards > 0 else 1.0, 4
                    ),
                    mean_wall_time_ms=round(float(np.mean([r.wall_time_ms for r in rows])), 3),
                )
            )

    return tuple(baseline_summaries), tuple(family_summaries)

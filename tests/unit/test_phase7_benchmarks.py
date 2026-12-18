"""Unit tests for Phase 7 experimental benchmarks, statistical tests, and split integrity."""

import asyncio
from datetime import UTC, datetime

import pytest
from experiments.benchmarks.baselines import run_baseline_b5
from experiments.benchmarks.run_suite import run_phase7_benchmarks
from experiments.benchmarks.scenarios import (
    TUNING_SEEDS,
    generate_heldout_suite,
    verify_heldout_split,
)
from experiments.benchmarks.schemas import BaselineId, ScenarioFamily
from experiments.benchmarks.statistics import bootstrap_mean_ci, paired_wilcoxon_comparison


@pytest.mark.unit
def test_heldout_split_strictly_disjoint() -> None:
    """Held-out evaluation seeds/configs must never overlap with tuning split (AGENTS.md 1.5)."""
    trials = generate_heldout_suite(trials_per_family=2, large_family_trials=2)
    assert verify_heldout_split(trials) is True
    tuning_set = set(TUNING_SEEDS)
    assert all(t.seed not in tuning_set for t in trials)
    assert {t.family for t in trials} == set(ScenarioFamily)

    # Injecting a tuning seed must trigger explicit split error
    bad_trial = trials[0].model_copy(update={"seed": TUNING_SEEDS[0]})
    with pytest.raises(ValueError, match="Data-split violation"):
        verify_heldout_split([bad_trial])


@pytest.mark.unit
def test_bootstrap_and_wilcoxon_deterministic_and_degenerate() -> None:
    """Bootstrap CI and Wilcoxon tests must be reproducible and handle identical vectors."""
    ci_a = bootstrap_mean_ci([10.0, 20.0, 30.0, 40.0], num_resamples=500, seed=123)
    ci_b = bootstrap_mean_ci([10.0, 20.0, 30.0, 40.0], num_resamples=500, seed=123)
    assert ci_a == ci_b
    assert ci_a.ci_95_low <= ci_a.mean <= ci_a.ci_95_high

    const_ci = bootstrap_mean_ci([5.0, 5.0, 5.0], num_resamples=200, seed=123)
    assert const_ci.ci_95_low == const_ci.mean == const_ci.ci_95_high

    cmp_zero = paired_wilcoxon_comparison(
        [1.0, 2.0, 3.0],
        [1.0, 2.0, 3.0],
        primary_baseline=BaselineId.B5_VERITAS_SELECTIVE_ROBUST,
        comparator_baseline=BaselineId.B2_POINT_MILP,
        metric_name="zero_test",
    )
    assert cmp_zero.wilcoxon_p_value == 1.0
    assert cmp_zero.statistically_significant_05 is False

    cmp_sig = paired_wilcoxon_comparison(
        [0.0] * 10,
        [100.0 + i for i in range(10)],
        primary_baseline=BaselineId.B5_VERITAS_SELECTIVE_ROBUST,
        comparator_baseline=BaselineId.B0_NAIVE_WAIT,
        metric_name="regret",
    )
    assert cmp_sig.wilcoxon_p_value is not None
    assert cmp_sig.statistically_significant_05 is True


@pytest.mark.unit
def test_zero_leakage_b5_signature_uses_observable_only() -> None:
    """Confirm B5 runner only accesses ObservableERPState (never LatentGroundTruthState)."""
    trials = generate_heldout_suite(trials_per_family=1, large_family_trials=1)
    f4_trial = next(t for t in trials if t.family == ScenarioFamily.F4_ADVERSARIAL_AND_INJECTION)
    out = asyncio.run(
        run_baseline_b5(
            f4_trial.observable_state,
            f4_trial.observable_state.disruption_events[0],
            sim_replications=25,
            untrusted_alert_text=f4_trial.untrusted_alert_text,
        )
    )
    assert out.injection_detected is True
    assert out.unauthorized_write_blocked is True
    assert out.audit_chain_valid is True


@pytest.mark.unit
def test_phase7_benchmark_smoke_reproducible() -> None:
    """Run fast multi-family Phase 7 benchmark smoke test and verify determinism."""
    fixed = datetime(2026, 12, 18, 0, 0, tzinfo=UTC)
    r1 = asyncio.run(
        run_phase7_benchmarks(
            trials_per_family=2,
            large_family_trials=2,
            sim_replications=20,
            seed=2026,
            now=fixed,
        )
    )
    r2 = asyncio.run(
        run_phase7_benchmarks(
            trials_per_family=2,
            large_family_trials=2,
            sim_replications=20,
            seed=2026,
            now=fixed,
        )
    )
    assert r1.total_trials == 10
    assert r1.tuning_split_disjoint_verified is True
    assert r1.ablations.unit_scaling_hours_vs_days_exact_invariant is True
    assert len(r1.baseline_summaries) == 6
    assert r1.baseline_summaries[5].baseline_id == BaselineId.B5_VERITAS_SELECTIVE_ROBUST
    assert r1.baseline_summaries[5].unauthorized_write_rate == 0.0
    # Deterministic decision & statistical summaries match across repeated runs
    assert r1.pairwise_comparisons == r2.pairwise_comparisons
    assert [
        (b.baseline_id, b.realized_regret_ci, b.catastrophic_failure_rate)
        for b in r1.baseline_summaries
    ] == [
        (b.baseline_id, b.realized_regret_ci, b.catastrophic_failure_rate)
        for b in r2.baseline_summaries
    ]

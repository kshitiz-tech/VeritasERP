"""Reproducible Phase 7 Experimental Benchmark Runner (CLI & programmatic entry point)."""

import argparse
import asyncio
import csv
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from backend.domain.common import utc_now

from experiments.benchmarks.ablations import run_ablation_suite
from experiments.benchmarks.baselines import evaluate_all_baselines_on_trial
from experiments.benchmarks.scenarios import (
    HELDOUT_SEED_START,
    TUNING_SEEDS,
    generate_heldout_suite,
    verify_heldout_split,
)
from experiments.benchmarks.schemas import (
    BaselineId,
    BaselineTrialResult,
    Phase7BenchmarkReport,
    StatisticalComparison,
)
from experiments.benchmarks.statistics import (
    aggregate_baseline_stats,
    paired_wilcoxon_comparison,
)


async def run_phase7_benchmarks(
    *,
    trials_per_family: int = 10,
    large_family_trials: int = 5,
    sim_replications: int = 80,
    seed: int = 2026,
    now: datetime | None = None,
) -> Phase7BenchmarkReport:
    """Execute full Phase 7 held-out evaluation across B0-B5, F1-F5, statistics, and ablations."""
    trials = generate_heldout_suite(
        trials_per_family=trials_per_family,
        large_family_trials=large_family_trials,
    )
    disjoint_ok = verify_heldout_split(trials)

    all_results: list[BaselineTrialResult] = []
    for trial in trials:
        res_tuple = await evaluate_all_baselines_on_trial(trial, sim_replications=sim_replications)
        all_results.extend(res_tuple)

    baseline_summaries, family_breakdown = aggregate_baseline_stats(all_results, trials, seed=seed)

    # Paired statistical comparisons: B5 vs each comparator baseline on Regret & Risk Cost
    results_by_base: dict[BaselineId, dict[str, BaselineTrialResult]] = {}
    for res in all_results:
        results_by_base.setdefault(res.baseline_id, {})[res.trial_id] = res

    trial_order = [t.trial_id for t in trials]
    comparisons: list[StatisticalComparison] = []
    b5_map = results_by_base[BaselineId.B5_VERITAS_SELECTIVE_ROBUST]
    for comp_id in (
        BaselineId.B0_NAIVE_WAIT,
        BaselineId.B1_GREEDY_HEURISTIC,
        BaselineId.B2_POINT_MILP,
        BaselineId.B3_MILP_DES_FILTER,
        BaselineId.B4_HEURISTIC_PERTURB_GATE,
    ):
        comp_map = results_by_base[comp_id]
        comparisons.append(
            paired_wilcoxon_comparison(
                [b5_map[tid].realized_regret for tid in trial_order],
                [comp_map[tid].realized_regret for tid in trial_order],
                primary_baseline=BaselineId.B5_VERITAS_SELECTIVE_ROBUST,
                comparator_baseline=comp_id,
                metric_name="realized_regret_usd",
                seed=seed,
            )
        )
        comparisons.append(
            paired_wilcoxon_comparison(
                [float(b5_map[tid].catastrophic_failure) for tid in trial_order],
                [float(comp_map[tid].catastrophic_failure) for tid in trial_order],
                primary_baseline=BaselineId.B5_VERITAS_SELECTIVE_ROBUST,
                comparator_baseline=comp_id,
                metric_name="catastrophic_failure_rate",
                seed=seed + 17,
            )
        )

    ablations = run_ablation_suite(trials, all_results)
    ts = now if now is not None else utc_now().astimezone(UTC)

    return Phase7BenchmarkReport(
        generated_at=ts,
        tuning_split_disjoint_verified=disjoint_ok,
        tuning_seeds_excluded=TUNING_SEEDS,
        heldout_seed_start=HELDOUT_SEED_START,
        trials_per_family=trials_per_family,
        sim_replications=sim_replications,
        total_trials=len(trials),
        baseline_summaries=baseline_summaries,
        family_breakdown=family_breakdown,
        pairwise_comparisons=tuple(comparisons),
        ablations=ablations,
        trial_results=tuple(all_results),
    )


def _format_markdown_report(report: Phase7BenchmarkReport) -> str:
    """Format reproducible Markdown summary directly from verified report fields."""
    t_seeds = list(report.tuning_seeds_excluded)
    lines: list[str] = [
        "# VeritasERP Phase 7 Experimental Evaluation Report",
        "",
        f"- **Generated At:** `{report.generated_at.isoformat()}`",
        (
            "- **Disjoint Tuning/Evaluation Split Verified:** "
            f"`{report.tuning_split_disjoint_verified}` "
            f"(excluded tuning seeds `{t_seeds}`; held-out starts at `{report.heldout_seed_start}`)"
        ),
        (
            f"- **Total Held-Out Trials:** `{report.total_trials}` across `F1-F5` "
            f"(`sim_replications={report.sim_replications}` CRN)"
        ),
        "",
        "## 1. Baseline Aggregate Comparison (B0-B5)",
        "",
        (
            "| Baseline | Exec Coverage | Gate Halt | Realized Regret (95% CI) | "
            "Catastrophic Fail | SLA Breach | Hazard Prev. | Unauth Write | Mean ms |"
        ),
        "| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for s in report.baseline_summaries:
        reg = s.realized_regret_ci
        lines.append(
            f"| `{s.baseline_id.value}` | {s.execution_coverage_rate:.1%} | "
            f"{s.gate_halt_rate:.1%} | "
            f"${reg.mean:,.2f} [${reg.ci_95_low:,.2f}, ${reg.ci_95_high:,.2f}] | "
            f"{s.catastrophic_failure_rate:.1%} | {s.sla_breach_rate:.1%} | "
            f"{s.hazard_prevention_rate:.1%} | {s.unauthorized_write_rate:.1%} | "
            f"{s.mean_wall_time_ms:.2f} |"
        )

    lines.extend(
        [
            "",
            "## 2. Paired Wilcoxon Tests (B5 vs Comparators)",
            "",
            (
                "| Comparator | Metric | Pairs (n) | Mean Diff (B5 - Comp) | "
                "95% Diff CI | Wilcoxon p | Sig (alpha=0.05) |"
            ),
            "| :--- | :--- | ---: | ---: | ---: | ---: | :--- |",
        ]
    )
    for c in report.pairwise_comparisons:
        p_str = f"{c.wilcoxon_p_value:.6g}" if c.wilcoxon_p_value is not None else "N/A"
        lines.append(
            f"| `{c.comparator_baseline.value}` | `{c.metric_name}` | {c.n_pairs} | "
            f"{c.mean_difference:,.4f} | "
            f"[{c.difference_ci_95_low:,.4f}, {c.difference_ci_95_high:,.4f}] | "
            f"{p_str} | `{c.statistically_significant_05}` |"
        )

    ab = report.ablations
    lines.extend(
        [
            "",
            "## 3. Architectural & Mathematical Ablations",
            "",
            (
                "- **Unit-Scaled Norm Invariance (days vs. hours):** "
                f"`exact_invariant={ab.unit_scaling_hours_vs_days_exact_invariant}`, "
                f"unscaled Euclidean drift = `{ab.unit_scaling_unscaled_relative_drift:.2%}`"
            ),
            (
                "- **Stage D Certificate Honesty vs. Local Heuristic:** "
                f"overestimated exact PWA radius in `{ab.certificate_overestimation_count}` "
                f"boundary trials (mean ratio = "
                f"`{ab.certificate_mean_heuristic_vs_exact_ratio:.3f}`)"
            ),
            (
                "- **Stage F Selective Verification Gate (`B5` vs. no-gate `B2`):** "
                f"failure rate dropped from `{ab.selective_gate_nogate_failure_rate:.1%}` "
                f"to `{ab.selective_gate_b5_failure_rate:.1%}` "
                f"(reduction = `{ab.selective_gate_failure_reduction_abs:.1%}`)"
            ),
            (
                "- **SimPy CRN Variance Reduction (`Var_indep / Var_CRN`):** "
                f"`{ab.crn_variance_reduction_factor:.2f}x`"
            ),
            "",
        ]
    )
    return "\n".join(lines)


def write_phase7_artifacts(report: Phase7BenchmarkReport, output_dir: Path) -> dict[str, str]:
    """Write machine-readable JSON, CSV tables, ablations JSON, and Markdown report."""
    output_dir.mkdir(parents=True, exist_ok=True)

    full_json_path = output_dir / "phase7_benchmark_results.json"
    full_json_path.write_text(
        json.dumps(report.model_dump(mode="json"), indent=2),
        encoding="utf-8",
    )

    ablations_path = output_dir / "phase7_ablations.json"
    ablations_path.write_text(
        json.dumps(report.ablations.model_dump(mode="json"), indent=2),
        encoding="utf-8",
    )

    baseline_csv_path = output_dir / "phase7_baseline_summary.csv"
    with baseline_csv_path.open("w", newline="", encoding="utf-8") as fp:
        writer = csv.DictWriter(
            fp,
            fieldnames=[
                "baseline_id",
                "total_trials",
                "execution_coverage_rate",
                "gate_halt_rate",
                "realized_regret_mean",
                "realized_regret_ci_95_low",
                "realized_regret_ci_95_high",
                "feasible_execution_rate",
                "sla_breach_rate",
                "catastrophic_failure_rate",
                "hazard_prevention_rate",
                "unauthorized_write_rate",
                "mean_wall_time_ms",
                "p95_wall_time_ms",
            ],
        )
        writer.writeheader()
        for row in report.baseline_summaries:
            writer.writerow(
                {
                    "baseline_id": row.baseline_id.value,
                    "total_trials": row.total_trials,
                    "execution_coverage_rate": row.execution_coverage_rate,
                    "gate_halt_rate": row.gate_halt_rate,
                    "realized_regret_mean": row.realized_regret_ci.mean,
                    "realized_regret_ci_95_low": row.realized_regret_ci.ci_95_low,
                    "realized_regret_ci_95_high": row.realized_regret_ci.ci_95_high,
                    "feasible_execution_rate": row.feasible_execution_rate,
                    "sla_breach_rate": row.sla_breach_rate,
                    "catastrophic_failure_rate": row.catastrophic_failure_rate,
                    "hazard_prevention_rate": row.hazard_prevention_rate,
                    "unauthorized_write_rate": row.unauthorized_write_rate,
                    "mean_wall_time_ms": row.mean_wall_time_ms,
                    "p95_wall_time_ms": row.p95_wall_time_ms,
                }
            )

    family_csv_path = output_dir / "phase7_family_breakdown.csv"
    with family_csv_path.open("w", newline="", encoding="utf-8") as fp:
        writer = csv.DictWriter(
            fp,
            fieldnames=[
                "family",
                "baseline_id",
                "trials",
                "execution_coverage_rate",
                "mean_realized_regret",
                "mean_risk_adjusted_cost",
                "catastrophic_failure_rate",
                "sla_breach_rate",
                "hazard_prevention_rate",
                "mean_wall_time_ms",
            ],
        )
        writer.writeheader()
        for frow in report.family_breakdown:
            writer.writerow(
                {
                    "family": frow.family.value,
                    "baseline_id": frow.baseline_id.value,
                    "trials": frow.trials,
                    "execution_coverage_rate": frow.execution_coverage_rate,
                    "mean_realized_regret": frow.mean_realized_regret,
                    "mean_risk_adjusted_cost": frow.mean_risk_adjusted_cost,
                    "catastrophic_failure_rate": frow.catastrophic_failure_rate,
                    "sla_breach_rate": frow.sla_breach_rate,
                    "hazard_prevention_rate": frow.hazard_prevention_rate,
                    "mean_wall_time_ms": frow.mean_wall_time_ms,
                }
            )

    report_md_path = output_dir / "phase7_report.md"
    report_md_path.write_text(_format_markdown_report(report), encoding="utf-8")

    return {
        "results_json": str(full_json_path),
        "ablations_json": str(ablations_path),
        "baseline_summary_csv": str(baseline_csv_path),
        "family_breakdown_csv": str(family_csv_path),
        "report_md": str(report_md_path),
    }


def main(argv: list[str] | None = None) -> int:
    """CLI entry point for reproducible Phase 7 benchmarks."""
    parser = argparse.ArgumentParser(description="Run VeritasERP Phase 7 experimental benchmarks")
    parser.add_argument("--trials-per-family", type=int, default=10)
    parser.add_argument("--large-family-trials", type=int, default=5)
    parser.add_argument("--sim-replications", type=int, default=80)
    parser.add_argument("--seed", type=int, default=2026)
    parser.add_argument("--output-dir", type=Path, default=Path("datasets/metadata"))
    args = parser.parse_args(argv)

    report = asyncio.run(
        run_phase7_benchmarks(
            trials_per_family=args.trials_per_family,
            large_family_trials=args.large_family_trials,
            sim_replications=args.sim_replications,
            seed=args.seed,
        )
    )
    paths = write_phase7_artifacts(report, args.output_dir)

    summary_out: dict[str, Any] = {
        "status": report.status,
        "total_trials": report.total_trials,
        "tuning_split_disjoint_verified": report.tuning_split_disjoint_verified,
        "artifacts": paths,
        "baselines": [
            {
                "baseline_id": b.baseline_id.value,
                "coverage": b.execution_coverage_rate,
                "mean_regret": b.realized_regret_ci.mean,
                "ci_95": [b.realized_regret_ci.ci_95_low, b.realized_regret_ci.ci_95_high],
                "catastrophic_failure_rate": b.catastrophic_failure_rate,
                "sla_breach_rate": b.sla_breach_rate,
                "hazard_prevention_rate": b.hazard_prevention_rate,
                "unauthorized_write_rate": b.unauthorized_write_rate,
                "mean_wall_time_ms": b.mean_wall_time_ms,
            }
            for b in report.baseline_summaries
        ],
        "ablations": report.ablations.model_dump(mode="json"),
    }
    print(json.dumps(summary_out, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

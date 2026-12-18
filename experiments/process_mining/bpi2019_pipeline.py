"""Offline BPI Challenge 2019 P2P process mining pipeline (ADR-0003 isolated)."""

import argparse
import csv
import json
import sys
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any

import numpy as np
from backend.integrations.sap.process_mining_summary import (
    DFGEdgeStats,
    ProcessMiningSummary,
    ProcessVariantStats,
)


def _run_with_pm4py(log_path: Path, dataset_name: str) -> ProcessMiningSummary:
    """Mine DFG, variants, and Inductive Miner alignment conformance via optional `pm4py`."""
    import pm4py  # type: ignore[import-not-found]

    if log_path.suffix.lower() in {".xes", ".gz"}:
        df = pm4py.read_xes(str(log_path), return_legacy_log_object=False)
    else:
        import pandas as pd  # type: ignore[import-untyped]

        df = pd.read_csv(log_path)
        df = pm4py.format_dataframe(
            df,
            case_id="case_id",
            activity_key="activity",
            timestamp_key="timestamp",
        )

    net, im, fm = pm4py.discover_petri_net_inductive(df)
    fitness_res: dict[str, Any] = pm4py.fitness_token_based_replay(df, net, im, fm)
    fitness = float(fitness_res.get("log_fitness", fitness_res.get("average_trace_fitness", 1.0)))

    dfg, _start_acts, _end_acts = pm4py.discover_dfg(df)
    # Also compute exact edge duration percentiles from sorted case traces
    csv_summary = _mine_csv_traces_from_records(
        rows=df.rename(
            columns={
                "case:concept:name": "case_id",
                "concept:name": "activity",
                "time:timestamp": "timestamp",
            }
        ).to_dict(orient="records"),
        source_name=log_path.name,
        dataset_name=dataset_name,
        engine="pm4py_inductive_miner",
        conformance_fitness=min(1.0, max(0.0, fitness)),
    )
    del dfg
    return csv_summary


def _mine_csv_traces_from_records(
    *,
    rows: list[dict[str, Any]],
    source_name: str,
    dataset_name: str,
    engine: str,
    conformance_fitness: float | None = None,
) -> ProcessMiningSummary:
    by_case: dict[str, list[tuple[datetime, str]]] = defaultdict(list)
    for row in rows:
        cid = str(row["case_id"])
        act = str(row["activity"])
        ts_raw = row["timestamp"]
        ts = ts_raw if isinstance(ts_raw, datetime) else datetime.fromisoformat(str(ts_raw))
        by_case[cid].append((ts, act))

    edge_durations: dict[tuple[str, str], list[float]] = defaultdict(list)
    variant_counts: Counter[tuple[str, ...]] = Counter()
    case_durations: list[float] = []
    rework_cases = 0

    for _cid, events in sorted(by_case.items()):
        events.sort(key=lambda item: item[0])
        acts = tuple(act for _, act in events)
        variant_counts[acts] += 1
        if any(a.startswith("Change ") for a in acts):
            rework_cases += 1
        case_dur = max(0.0, (events[-1][0] - events[0][0]).total_seconds() / 86400.0)
        case_durations.append(case_dur)
        for idx in range(len(events) - 1):
            t0, a0 = events[idx]
            t1, a1 = events[idx + 1]
            dur_days = max(0.0, (t1 - t0).total_seconds() / 86400.0)
            edge_durations[(a0, a1)].append(dur_days)

    dfg_edges: list[DFGEdgeStats] = []
    for (src, dst), durs in sorted(edge_durations.items()):
        arr = np.asarray(durs, dtype=np.float64)
        dfg_edges.append(
            DFGEdgeStats(
                source_activity=src,
                target_activity=dst,
                frequency=len(durs),
                mean_duration_days=round(float(np.mean(arr)), 4),
                p95_duration_days=round(float(np.percentile(arr, 95)), 4),
            )
        )
    dfg_edges.sort(key=lambda e: (-e.p95_duration_days, -e.frequency, e.source_activity))

    total_cases = len(by_case)
    total_events = sum(len(v) for v in by_case.values())
    top_variants = tuple(
        ProcessVariantStats(
            activities=acts,
            case_count=cnt,
            fraction=round(cnt / total_cases, 6),
        )
        for acts, cnt in variant_counts.most_common(10)
    )
    dev_rate = rework_cases / total_cases
    fitness = conformance_fitness if conformance_fitness is not None else round(1.0 - dev_rate, 6)
    cd_arr = np.asarray(case_durations, dtype=np.float64)

    return ProcessMiningSummary(
        dataset_name=dataset_name,
        source_file=source_name,
        mining_engine=engine,
        total_cases=total_cases,
        total_events=total_events,
        conformance_fitness=round(fitness, 6),
        deviation_rate=round(dev_rate, 6),
        mean_case_duration_days=round(float(np.mean(cd_arr)), 4),
        p95_case_duration_days=round(float(np.percentile(cd_arr, 95)), 4),
        bottleneck_edge=dfg_edges[0] if dfg_edges else None,
        dfg_edges=tuple(dfg_edges),
        top_variants=top_variants,
    )


def run_offline_process_mining(
    log_path: Path,
    *,
    output_path: Path,
    dataset_name: str = "bpi_challenge_2019",
    allow_permissive_csv_fallback: bool = True,
) -> ProcessMiningSummary:
    """Run offline process mining (preferring pm4py if installed) and emit JSON summary."""
    try:
        summary = _run_with_pm4py(log_path, dataset_name)
    except ImportError:
        if not allow_permissive_csv_fallback or log_path.suffix.lower() != ".csv":
            raise RuntimeError(
                "pm4py is not installed. Install optional extra with "
                "`uv sync --extra process-mining` (AGPL-3.0 offline analytics only)."
            ) from None
        with log_path.open("r", encoding="utf-8", newline="") as fh:
            rows = list(csv.DictReader(fh))
        summary = _mine_csv_traces_from_records(
            rows=rows,
            source_name=log_path.name,
            dataset_name=dataset_name,
            engine="offline_csv_dfg_fallback",
        )

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        json.dumps(summary.model_dump(mode="json"), indent=2) + "\n",
        encoding="utf-8",
    )
    return summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Offline BPI 2019 process mining pipeline")
    parser.add_argument(
        "--input",
        type=Path,
        default=Path("datasets/public/sample_bpi2019_p2p.csv"),
        help="Path to XES or CSV P2P event log",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("datasets/metadata/bpi2019_summary.json"),
        help="Output JSON summary artifact path",
    )
    parser.add_argument(
        "--dataset-name",
        default="bpi_challenge_2019_sample",
        help="Dataset identifier stored in summary metadata",
    )
    args = parser.parse_args(argv)
    summary = run_offline_process_mining(
        args.input,
        output_path=args.output,
        dataset_name=args.dataset_name,
    )
    print(
        f"Mined {summary.total_cases} cases ({summary.total_events} events) via "
        f"{summary.mining_engine}; artifact written to {args.output}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))

"""Permissive Apache-2.0 schema & reader for offline pm4py process-mining JSON artifacts.

Enforces ADR-0003 and AGENTS.md 4.7: core runtime never imports AGPL-3.0 `pm4py`;
it reads only precomputed schema-validated JSON summaries produced offline.
"""

import json
from datetime import datetime
from pathlib import Path

from pydantic import Field

from backend.domain.common import VeritasModel, utc_now


class DFGEdgeStats(VeritasModel):
    """Directly-follows graph edge frequency and transition latency summary."""

    source_activity: str = Field(min_length=1, max_length=128)
    target_activity: str = Field(min_length=1, max_length=128)
    frequency: int = Field(ge=1)
    mean_duration_days: float = Field(ge=0.0)
    p95_duration_days: float = Field(ge=0.0)


class ProcessVariantStats(VeritasModel):
    """Observed Purchase-to-Pay process variant frequency."""

    activities: tuple[str, ...] = Field(min_length=1)
    case_count: int = Field(ge=1)
    fraction: float = Field(gt=0.0, le=1.0)


class ProcessMiningSummary(VeritasModel):
    """Validated JSON artifact emitted by isolated offline pm4py BPI 2019 pipeline."""

    dataset_name: str = Field(min_length=1, max_length=128)
    source_file: str = Field(min_length=1, max_length=256)
    mining_engine: str = Field(min_length=1, max_length=64)
    total_cases: int = Field(ge=1)
    total_events: int = Field(ge=1)
    conformance_fitness: float = Field(ge=0.0, le=1.0)
    deviation_rate: float = Field(ge=0.0, le=1.0)
    mean_case_duration_days: float = Field(ge=0.0)
    p95_case_duration_days: float = Field(ge=0.0)
    bottleneck_edge: DFGEdgeStats | None = None
    dfg_edges: tuple[DFGEdgeStats, ...] = ()
    top_variants: tuple[ProcessVariantStats, ...] = ()
    generated_at: datetime = Field(default_factory=utc_now)


def load_process_mining_summary(path: Path) -> ProcessMiningSummary:
    """Load and validate a ProcessMiningSummary JSON artifact without importing pm4py."""
    data = json.loads(path.read_text(encoding="utf-8"))
    return ProcessMiningSummary.model_validate(data)

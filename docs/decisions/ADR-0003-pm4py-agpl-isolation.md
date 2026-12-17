# ADR-0003: Isolating `pm4py` (AGPL-3.0) from the Core Permissive Runtime

- **Status:** Accepted (Phase 0 — Pending Collaborator License Confirmation)
- **Date:** 2026-12-16

## Context
Section 10 requires process mining using `pm4py` on public procurement logs (such as BPI Challenge 2019, CC BY 4.0) to discover process bottlenecks, conformance deviations, and directly-follows graphs (DFGs) that inform disruption scenarios. Meanwhile, the rest of the VeritasERP stack (`FastAPI`, `Pydantic`, `SQLAlchemy`, `OR-Tools`, `SimPy`, `NetworkX`, `SciPy`, `Scikit-learn`, `PyTorch`, `@ui5/webcomponents-react`) uses permissive licenses (MIT, BSD-3-Clause, Apache-2.0).

## Investigation Findings
- **PM4Py is licensed under GNU AGPL-3.0** (`AGPL-3.0-only` / dual commercial license).
- Under AGPL-3.0, importing and linking `pm4py` directly inside a networked web server (e.g., FastAPI backend) obligates distributing the entire combined server source under AGPL-3.0 to network users.

## Decision
1. **License VeritasERP core under Apache-2.0** (compatible with OR-Tools and SAP UI5 Web Components) unless the collaborator explicitly prefers AGPL-3.0 for the whole project.
2. **Isolate `pm4py` in an optional `process-mining` dependency group (`pyproject.toml` `[project.optional-dependencies]`) and standalone offline analytics scripts/jobs** (`experiments/process_mining/`).
3. Offline `pm4py` jobs parse XES/CSV logs (e.g., BPI Challenge 2019) and export schema-validated JSON summary artifacts (DFG edge durations, bottleneck percentiles, variant frequencies, conformance rates) into `datasets/metadata/`. The core runtime reads only those JSON artifacts—never importing `pm4py` at web-server runtime.

## Consequences
- **Positive:** Preserves permissive Apache-2.0 compatibility for the core backend and frontend while still using full `pm4py` Inductive Miner, alignment conformance checking, and DFG diagnostics in reproducible offline pipelines.
- **Negative:** Live interactive re-mining of arbitrary uploaded XES files inside the FastAPI server requires either triggering an isolated subprocess/optional plugin under AGPL awareness or using a permissive custom DFG parser for lightweight statistics.

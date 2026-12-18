# VeritasERP: Robustness-Aware Enterprise AI Agent

> **Implementation Status:** **Phase 6 (FastAPI API & Enterprise UI5 Frontend) Complete.**
> Domain models, SQLAlchemy/Alembic persistence schema, seeded Digital Twin (`small_v1`/`medium_v1`/`large_v1`) with strict leakage isolation, `ERPDataProvider` + OData V2/V4 `SAPSandboxProvider`, NetworkX Knowledge Graph, statistical prediction baselines, SimPy Monte Carlo DES (CRN), OR-Tools MILP + exhaustive oracle, Decision Robustness Core (Stages A–F), 8-role `VeritasWorkflowOrchestrator`, RBAC/prompt-injection/audit-hash-chain `GovernanceService`, isolated offline `pm4py` process mining, FastAPI REST API (`/api/v1/*`), and the 8-page React + TypeScript + `@ui5/webcomponents-react` cockpit (including interactive Robustness Laboratory sliders) are implemented and tested. Phases 7–8 (Experimental Benchmarks, Deployment & Publication) are upcoming.

## Overview

**VeritasERP** is an open-source, research-grounded enterprise AI system for **procurement and supply chain disruption mitigation** built to integrate with SAP S/4HANA APIs, reason over enterprise dependency graphs, simulate and optimize mitigation decisions, and **mathematically quantify decision robustness under uncertainty** before recommending or executing any operational action.

### Central Research Question

> *How can an enterprise AI agent determine whether its recommended business decision is sufficiently robust to uncertainty, missing information, and measurement errors in enterprise data?*

Unlike generic LLM wrappers or chatbot-first demos, VeritasERP strictly separates concerns:
- **Deterministic algorithms and mathematical solvers** compute costs, feasibility, discrete-event simulations, constrained optima, and robustness radii/bounds.
- **LLMs** handle unstructured disruption interpretation, tool orchestration, and evidence-grounded counterfactual explanation—never arithmetic, optimization, or fabrication of ERP state.
- **Human-in-the-loop governance** enforces explicit authorization before any consequential write action, with explicit separation between live SAP, SAP Sandbox, synthetic digital-twin, and public-dataset operating modes.

## What Exists Today (Phase 0 Deliverables)

| Deliverable | Document | Status |
| :--- | :--- | :--- |
| 1. SAP Integration Feasibility Assessment | [docs/sap/integration_feasibility.md](docs/sap/integration_feasibility.md) | Complete |
| 2. Preliminary Literature Review & Verified Bibliography | [research/literature/literature_review.md](research/literature/literature_review.md) & [references.bib](research/literature/references.bib) | Complete |
| 3. Procurement & Robustness Mathematical Formulation | [research/mathematical_notes/procurement_and_robustness_formulation.md](research/mathematical_notes/procurement_and_robustness_formulation.md) | Complete |
| 4. System Architecture & Justification | [docs/architecture/system_architecture.md](docs/architecture/system_architecture.md) & [ADRs](docs/decisions/ADR-0001-modular-monolith-and-tech-stack.md) | Complete |
| 5. Dependency, License & Infrastructure Assessment | [docs/development/dependency_and_infrastructure_assessment.md](docs/development/dependency_and_infrastructure_assessment.md) | Complete |
| 6 & 7. Development Roadmap & Technical Risk Register | [docs/development/roadmap_and_risks.md](docs/development/roadmap_and_risks.md) | Complete |
| 8 & 9. Minimal Prototype Spec & Phase 1 Acceptance Criteria | [docs/development/prototype_and_phase1_acceptance.md](docs/development/prototype_and_phase1_acceptance.md) | Complete |
| Repository Engineering & Agent Rules | [AGENTS.md](AGENTS.md) | Complete |

## Operating Modes (Planned)

VeritasERP will surface its active data-source mode on every API response, audit record, and UI view:
1. **`SYNTHETIC_TWIN`** (Default offline reproducible mode): Deterministic/seeded synthetic manufacturing ERP digital twin with strict separation between observable state and latent simulator ground truth.
2. **`SAP_SANDBOX`**: Live read-only retrieval against `https://sandbox.api.sap.com/s4hanacloud/...` (SAP Business Accelerator Hub personal `APIKey`). Write actions route to local simulation (`SIMULATED_EXECUTION`) because the shared SAP Sandbox rejects persistent writes.
3. **`PUBLIC_DATASET`**: Event-log analytics and process-mining benchmarks (e.g., BPI Challenge 2019, CC BY 4.0) explicitly scoped to Purchase-to-Pay event traces rather than full ERP master/inventory state.
4. **`SAP_LIVE`**: Target enterprise/private S/4HANA tenant integration (OAuth 2.0 / Basic + `x-csrf-token`), write-gated behind simulation, policy checks, and explicit human approval.

## Local Environment Observed (Phase 0 Audit)

Verified on the target workstation during Phase 0:
- **OS / CPU / RAM / Disk:** Linux x86_64, 16 CPUs (AMD Ryzen 7 8840HS), 14 GiB RAM, 48 GiB free disk.
- **Runtimes & Tooling:** Python 3.12.3, `uv` 0.9.9, Node.js v20.20.2, npm 10.8.2, git 2.43.0.
- **Constraints Noted:** Docker CLI 29.1.3 is installed, but the Docker daemon is currently unreachable from the workspace session (`unreachable_or_permission_denied`), and no `psql` client is installed globally yet. See [dependency_and_infrastructure_assessment.md](docs/development/dependency_and_infrastructure_assessment.md) for local database and test workflows.

## Collaborator Workflow

This repository is structured as a collaborative engineering and research build: core mathematical derivations, solver formulations, and critical components include explicit learning checkpoints and self-implementation opportunities documented in [roadmap_and_risks.md](docs/development/roadmap_and_risks.md).

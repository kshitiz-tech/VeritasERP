# Minimal End-to-End Prototype Specification & Phase 1 Acceptance Criteria

**Phase 0 Deliverables 8 & 9**

---

## 1. Minimal End-to-End Prototype Specification (Target Milestone across Phases 1–5)

To validate the entire VeritasERP thesis cleanly before scaling to large enterprise topologies and benchmarks, the minimal end-to-end prototype implements **Scenario `PROT-001` (Single-Component Procurement Disruption)**:

### 1.1 Deterministic Scenario Setup (`seed = 42`, `SYNTHETIC_TWIN` mode)
- **Enterprise Network:**
  - 1 Manufacturing Facility (`PLANT-01`, capacity 200 units/day)
  - 2 Warehouses (`WH-MAIN` holding 100 units of critical component `MAT-VALVE-01` [noisy observed inventory: $100 \pm 10$ units], `WH-EAST` holding 40 substitute/transferable units)
  - 1 Finished Good (`FG-PUMP-900`) with 1:1 BOM requiring `MAT-VALVE-01`
  - 2 Production Orders (`PROD-101` for 200 units due Day 10; `PROD-102` for 100 units due Day 18)
  - 2 Downstream Sales Orders (`SO-501` for Customer `CUST-ALPHA`, penalty $\pi = \$1{,}200$/day after Day 12, hard SLA limit Day 20; `SO-502` for `CUST-BETA`)
  - 1 Open Purchase Order (`PO-4500001` from incumbent `SUP-PRIMARY` for 200 units of `MAT-VALVE-01` at $\$50$/unit, originally scheduled Day 5)
  - 1 Qualified Backup Supplier (`SUP-BACKUP` at $\$68$/unit, switching/onboarding fee $K_2 = \$1{,}800$, MOQ 50 units, capacity 250 units, lead time $\tau_2 = 6 \pm 1.2$ days)
- **Disruption Event (`DISR-001`):** `SUP-PRIMARY` reports an unscheduled shipment delay estimated at $\hat{\Delta \tau}_1 = 10$ days (uncertainty $\sigma_\tau = 2.5$ days; effective arrival Day 15 vs. original Day 5), while `WH-MAIN` can cover only half of `PROD-101` before stockout.

### 1.2 Walkthrough Mapping to All 16 Project Acceptance Criteria (Section 23)
1. **Load reproducible state:** Load `SYNTHETIC_TWIN(config="small_v1", seed=42)` with explicit mode badge (`SYNTHETIC_TWIN`) and optionally fetch live read-only partner/material reference metadata if `SAPSandboxProvider` key is configured.
2. **SAP sandbox verification (when key available):** Retrieve at least one authentic S/4HANA entity (e.g., `API_BUSINESS_PARTNER/A_BusinessPartner?$top=2` or `API_MATERIAL_STOCK_SRV`) tagged with `source="sap_sandbox"` without merging unlinked demo records silently into the optimization graph.
3. **Introduce disruption:** Inject `DISR-001` into observable state (`ObservableERPState`), hiding latent true delay $\Delta \tau_1^{\text{true}} = 12$ days from agents.
4. **Graph impact propagation:** NetworkX traversal from `SUP-PRIMARY` $\to$ `PO-4500001` $\to$ `MAT-VALVE-01` $\to$ `PROD-101` $\to$ `SO-501` $\to$ `CUST-ALPHA` identifies exact downstream affected orders and `WH-EAST` transferable substitute stock.
5. **Candidate mitigation strategies ($\ge 3$):**
   - $a_1$ (`WAIT`): Wait for delayed `PO-4500001` (arrives Day 15 $\implies$ 3 days late on `SO-501`).
   - $a_2$ (`EXPEDITE`): Expedite incumbent PO (air freight $\$12$/unit, cuts delay to 5 days, arrives Day 10).
   - $a_3$ (`SWITCH_SUPPLIER`): Emergency PO to `SUP-BACKUP` for 200 units (lead time 6 days, switching fee $\$1{,}800$).
   - $a_4$ (`TRANSFER_AND_SPLIT`): Transfer 40 units from `WH-EAST` (cost $\$15$/unit, 1 day) + expedite/split remainder, or test a budget-violating / SLA-violating option $a_5$ (`LOW_BUDGET_SLOW_OCEAN`, arrives Day 22 $>$ hard SLA Day 20).
6. **Reject infeasible strategies explicitly:** Reject $a_5$ citing `ConstraintViolation(constraint="HARD_SLA_DEADLINE", limit=20, value=22)` and reject any sub-MOQ split ($<50$ units at `SUP-BACKUP`) citing `MIN_ORDER_QUANTITY`.
7. **Deterministic cost computation:** Deterministic engine computes itemized cost breakdown (procurement, transport, holding, production disruption, penalty, switching) for all feasible $a_1 \dots a_4$.
8. **Optimal action selection:** OR-Tools/SciPy MILP + candidate evaluator selects optimal feasible strategy $a^*(\mathbf{x})$ (cross-checked on this small instance against exhaustive enumeration with $0$ optimality gap).
9. **Monte Carlo uncertainty estimation:** SimPy discrete-event simulator runs $N = 500$ Common-Random-Numbers (CRN) rollouts per feasible strategy reporting mean cost, 95% CI, stockout probability, SLA miss probability, and $\text{CVaR}_{0.95}$.
10. **Decision robustness verification:**
    - Compute Stage A/B/C exact radius $r^*(\mathbf{x})$ under standardized diagonal metric $S = \text{diag}(1/\sigma_i)$ (and compare against raw unscaled vs. Mahalanobis norm), identifying closest rival action and nearest feasibility boundary.
    - Compute $\varepsilon$-regret radius $r^*_\varepsilon(\mathbf{x})$ for $\varepsilon = \$500$ and tag certificate status (`EXACT` for analytical/QP linear slice; `FEASIBLE_UPPER_BOUND` + `HEURISTIC_ESTIMATE` labeled transparently for SimPy nonlinear cost).
11. **Counterfactual explanation:** Report exact counterfactual threshold, e.g., *"Switching/Expediting ($a^*$) beats Waiting ($a_1$) under $\hat{\Delta \tau}_1 = 10$ days; if primary supplier delay drops below $d^*$ days (exact computed crossover), Waiting becomes cost-optimal."*
12. **Evidence-grounded explanation:** Structured JSON + narrative linking every cost, probability, constraint, and radius field to deterministic tool output IDs.
13. **Human approval request:** Policy gate evaluates financial commitment & robustness margin; emits `ApprovalRequest(status="PENDING_APPROVAL", recommended_verdict=...)`.
14. **Simulated execution:** Upon recorded operator approval via CLI/API, execute action inside simulator environment (`ExecutionMode="SIMULATED"`), recording realized outcome under hidden true state $\mathbf{x}^{\text{true}}$ without touching live SAP.
15. **Complete audit history:** Append immutable `AuditEvent` chain linking disruption ingestion, graph query, predictions, simulations, optimization, robustness check, approval, and execution.
16. **Single-command reproduction:** `make demo-prototype` (or `python -m scripts.run_prototype --seed 42`) reproduces identical JSON artifacts and summary metrics deterministically.

---

## 2. Phase 1 Acceptance Criteria (Milestone 1: Enterprise Foundation)

Phase 1 will be considered **complete** only when ALL of the following objectively verifiable criteria pass:

### 2.1 Repository & Tooling Setup
1. Git repository initialized with clean `pyproject.toml`, `uv.lock`, `.env.example` (no secrets), `.gitignore`, and the Phase 1 package skeleton (`backend/core`, `backend/domain`, `backend/integrations/sap`, `backend/persistence`, `tests/unit`, `tests/integration`).
2. `uv run ruff check .`, `uv run ruff format --check .`, and `uv run mypy backend` exit with code `0`.

### 2.2 Domain & Persistence Integrity
3. All 19 core domain entities defined in `backend/domain/` with Pydantic v2 strict validation (rejecting negative quantities, negative costs, invalid currencies, inverted date windows, missing provenance, and missing uncertainty metadata where required).
4. SQLAlchemy 2.0 ORM models + initial Alembic migration cleanly create all transactional and audit tables (`alembic upgrade head` and `alembic downgrade base` round-trip verified against PostgreSQL—or documented local/CI Postgres test harness).

### 2.3 Synthetic Digital Twin Foundation
5. `SyntheticERPProvider` deterministically generates `small`, `medium`, and `large` enterprise topologies from fixed `seed` + versioned YAML/JSON config, outputting bit-identical `ObservableERPState` across repeated runs with the same seed.
6. Explicit structural isolation verified by unit test: agents/providers expose only `ObservableERPState` and cannot read `LatentGroundTruthState`.

### 2.4 SAP Integration Layer (Real Contract + Sandbox Read Support)
7. `ERPDataProvider` protocol implemented by `SyntheticERPProvider` and `SAPSandboxProvider` (plus typed stubs/interface tests for `SAPLiveProvider` and `PublicDatasetProvider`), with unified OData V2 (`d.results`, `__next`) and OData V4 (`value`, `@odata.nextLink`) parsing, retry/backoff on `429`/`5xx`, timeout handling, and structured errors.
8. **Offline CI Contract Tests Pass:** `respx`-mocked tests using sanitized authentic SAP S/4HANA OData V2/V4 payload fixtures (`API_BUSINESS_PARTNER`, `API_PRODUCT_SRV`, `API_PURCHASEORDER_PROCESS_SRV` / `CE_PURCHASEORDER_0001`, `API_MATERIAL_STOCK_SRV`) pass 100% offline.
9. **Read-Only Safety Enforced:** Any attempt to call mutating write methods on `SAPSandboxProvider` raises `ReadOnlyProviderError` and logs a structured security/governance event.
10. **Optional Live Sandbox Check:** Documented live smoke script works cleanly when `SAP_SANDBOX_API_KEY` is present in `.env`, and skips gracefully with explicit status when absent.

### 2.5 Test Suite Gate
11. `uv run pytest tests/unit tests/integration` passes with 100% passing assertions (no skipped unit tests or relaxed domain checks) and $\ge 85\%$ coverage on `backend/domain/` and `backend/integrations/sap/`.

---

## 3. Approval Checkpoint Before Phase 1

Before generating code for Phase 1, collaborator confirmation is requested on:
1. **Project License (ADR-0003):** Confirm **Apache-2.0** for core VeritasERP with `pm4py` (AGPL-3.0) isolated to optional offline `process-mining` tools.
2. **Database Workflow:** Confirm PostgreSQL 16 via `docker-compose.yml` (host shell / GitHub Actions CI) alongside fast unit/SQLite-schema-isolated unit checks inside sandboxed sessions where the Docker daemon is inaccessible.
3. **Phase 1 Scope Approval:** Proceed with Milestone 1 implementation (`backend/domain`, `backend/persistence`, `SyntheticERPProvider`, `SAPSandboxProvider`, and test/CI foundation).

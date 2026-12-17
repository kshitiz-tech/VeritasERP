# System Architecture & Technical Justification

**Phase 0 Deliverable 4** | **Pattern:** Modular Monolith (Python 3.12 Backend + React/TypeScript UI5 Frontend)

---

## 1. End-to-End Logical Pipeline

VeritasERP follows a deterministic-core, agent-orchestrated 11-layer pipeline (Section 4):

```text
[1] SAP / ERP Integration Layer
        (SAPSandboxProvider | SAPLiveProvider | SyntheticERPProvider | PublicDatasetProvider)
        │  Raw JSON / OData V2 & V4 / XES / Digital Twin Snapshots
        ▼
[2] Enterprise Data Normalization & Provenance Tagging
        (Pydantic v2 canonical entities + units + SourceProvenance + DataCompleteness)
        │  ObservableERPState (strictly isolated from LatentGroundTruthState)
        ▼
[3] Enterprise Knowledge Graph (NetworkX Directed Heterogeneous Graph)
        (BFS/DFS propagation, cycle checks, critical paths, substitutes, subgraph extraction)
        │  DisruptionImpactSubgraph + DownstreamExposure
        ▼
[4] Disruption Detection & Triage
        (Structured schema parser for delay alerts, stock shortfalls, outage signals)
        │
        ▼
[5] Agent Orchestration (Typed Workflow / State Machine; Optional LangGraph)
        ├── Disruption Analyst ──► Dependency Analyst ──► Strategy Planner
        │                                                       │
        ▼                                                       ▼
[6] Statistical Prediction Engine                      [7] Simulation Engine (SimPy)
    (Delay/demand/stockout intervals, calibration)         (Monte Carlo CRN, CVaR, SLAs)
        │                                                       │
        └───────────────────────┬───────────────────────────────┘
                                ▼
[8] Constrained Optimization Engine (OR-Tools / SciPy MILP)
    (Feasibility filtering, exact cost J(a;x), exhaustive small-instance oracle)
                                │
                                ▼
[9] Decision Robustness Verification (Stages A–F)
    (Unit-scaled r*(x), feasibility vs. optimality flips, r_eps*(x), counterfactuals,
     verification verdict: PROCEED / REQUEST_INFO / ESCALATE / RECALCULATE / ABSTAIN)
                                │
                                ▼
[10] Policy, Governance & Authorized Execution
     (RBAC, untrusted-input sanitization, read-only default, human approval gate,
      idempotency keys, SAP dry-run / Simulator execution / Authorized Live Write)
                                │
                                ▼
[11] Audit, Persistence & Observability
     (PostgreSQL + Alembic, append-only hash-chained AuditEvent log, OpenTelemetry)
```

---

## 2. Core Architectural Design Principles & Justifications

### 2.1 Modular Monolith Before Microservices
- **Why:** Transactional consistency between a `Decision`, its `RobustnessCertificate`, the `ApprovalRequest`, and the `AuditEvent` trail is trivial in one PostgreSQL-backed monolith and error-prone across microservices. Latency budgets and single-machine experiments (14 GiB RAM) favor in-process Python calls between NumPy/NetworkX/SimPy/OR-Tools over HTTP/gRPC serialization.
- **Boundary enforcement:** Strict layered imports (`domain` has zero framework dependencies; `optimization`, `robustness`, `simulation`, `graph` depend only on `domain` and math libraries—never on `agents` or `api`).

### 2.2 Domain Model & Transactional Persistence (Section 6)
All 19 core domain entities (`Supplier`, `Material`, `PurchaseOrder`, `PurchaseOrderItem`, `Warehouse`, `InventoryRecord`, `BillOfMaterials`, `ProductionOrder`, `ProductionFacility`, `SalesOrder`, `Customer`, `Shipment`, `DisruptionEvent`, `BusinessAction`, `BusinessConstraint`, `Decision`, `RobustnessCertificate`, `ApprovalRequest`, `AuditEvent`) live in `backend/domain/` as **Pydantic v2** immutable/validated models carrying:
- Explicit typed IDs, ISO-8601 UTC timestamps, physical units (`QuantityWithUnit`, `MoneyAmount(amount, currency)`),
- `SourceProvenance(source_type, system_id, endpoint, fetched_at, is_simulated)`,
- `UncertaintyMetadata(std_error, lower_95, upper_95, completeness_status)`.

Transactional entities map to SQLAlchemy 2.0 ORM models in `backend/persistence/` managed exclusively via **Alembic** migrations against **PostgreSQL**.

### 2.3 Digital Twin Leakage Barrier (Section 8)
To guarantee scientifically valid experiments:
```text
SyntheticERPGenerator(seed, scenario_config)
  ├──► LatentGroundTruthState   ──► SimulatorEvaluator & BenchmarkOracle ONLY
  └──► ObservationModel(noise, missingness, staleness)
         └──► ObservableERPState ──► ERPDataProvider ──► Agents / Optimizers / Robustness
```
Python module boundaries and constructor types enforce that `DecisionContext` accepts *only* `ObservableERPState`. Unit tests assert that mutating hidden latent fields never changes observable inputs unless emitted through the observation noise channel.

### 2.4 Enterprise Knowledge Graph (Section 7)
- **Implementation:** **NetworkX `MultiDiGraph`** initially (deferring Neo4j until persistent graph analytics / large-scale multi-user traversal justifies running a JVM graph server).
- **Schema:**
  - Nodes: `Supplier`, `Material`, `Warehouse`, `PurchaseOrder`, `ProductionOrder`, `ProductionFacility`, `SalesOrder`, `Customer`.
  - Directed typed edges: `SUPPLIES` (`Supplier -> Material`), `CONTAINS` (`PurchaseOrder -> Material` / `BOM -> Component`), `REQUIRES` (`ProductionOrder -> Material`), `STORED_AT` (`Material -> Warehouse`), `PRODUCES` (`ProductionFacility/Order -> Material`), `FULFILLS` (`ProductionOrder/Inventory -> SalesOrder`), `DEPENDS_ON`, `DELIVERS_TO` (`SalesOrder -> Customer`).
- **Algorithms:** BFS/DFS downstream ripple propagation, cycle detection (`nx.simple_cycles` / DAG validation for BOM explosion), critical-path slack calculation on temporal order-delivery DAGs, dependency centrality/impact scoring, and local disruption subgraph extraction.
- **No premature GNNs:** Deterministic graph traversal and topological criticality features are evaluated first; PyTorch Geometric GNNs are deferred to optional Phase 7 research baselines.

### 2.5 Orchestration Architecture (Section 11)
- **Deterministic Typed State Machine First:** The 8 logical roles (`DisruptionAnalyst`, `DependencyAnalyst`, `StrategyPlanner`, `SimulationSpecialist`, `OptimizationSpecialist`, `VerificationSpecialist`, `GovernanceSpecialist`, `ExplanationSpecialist`) operate over a single typed `AgentWorkflowState` Pydantic schema.
- **Why not start with multi-agent LLM chat?** In an analytical decision pipeline, routing between graph query $\to$ prediction $\to$ simulation $\to$ MILP $\to$ robustness check $\to$ governance is naturally a **deterministic DAG with bounded conditional edges** (e.g., `REQUEST_INFO` retry loop capped at `max_steps`). LLMs are invoked **strictly at bounded nodes**:
  1. Parsing unstructured disruption emails/alerts into typed `DisruptionEvent` extraction proposals (validated against ERP IDs—never creating records),
  2. Proposing qualitative candidate strategy parameters if non-standard options exist (always checked for feasibility deterministically),
  3. Generating counterfactual/traceable natural-language summaries referencing exact tool-output IDs.
- **Budgets & Guardrails:** Hard step limits, per-call timeouts, token caps, and deterministic fallback if no LLM API key is configured (verifying the entire optimization/robustness system works 100% deterministically without an LLM!).

### 2.6 Security & Threat Model Summary (Section 16)
1. **Indirect Prompt Injection (Greshake et al., 2023):** Supplier delay emails, SAP text descriptions (`PurchaseOrderItemText`), and external notes are wrapped as untrusted data blocks with stripped control formatting; tool-call schemas reject free-form action parameters not validated against authorized ERP entities.
2. **Read-Only Default & Write Gate:** `ExecutionService` defaults to `SIMULATE_ONLY`. Live writes require RBAC role verification, non-expired `ApprovalRequest(status="APPROVED")`, pre-execution dry-run simulation pass, idempotency token, and hash-chained `AuditEvent` persistence (`prev_hash` + `payload_hash`).
3. **Data Minimization:** Sensitive vendor pricing, credentials, and PII are redacted before any external LLM provider call; local/open models or LLM-free deterministic modes run fully offline.

### 2.7 Enterprise Frontend (Section 17)
Built with **React + TypeScript + Vite + `@ui5/webcomponents-react`** (SAP Fiori-consistent components), organized around the 8 analytical views:
1. Enterprise Overview
2. Disruption Investigation
3. Enterprise Dependency Graph (interactive subgraph & ripple highlighting)
4. Strategy Comparison
5. Robustness Laboratory (interactive slider perturbations, decision-boundary curves, $r^*(\mathbf{x})$, regret curves)
6. Approval Center
7. Audit Explorer
8. Research Benchmark Dashboard (explicitly separating verified experiment outputs from clearly labeled demo data).

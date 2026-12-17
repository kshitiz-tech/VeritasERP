# ADR-0001: Modular Monolith Architecture & Core Technology Stack

- **Status:** Accepted (Phase 0)
- **Date:** 2026-12-16
- **Deciders:** Collaborator + System Architect

## Context
VeritasERP spans 11 logical subsystems (SAP integration, normalization, knowledge graph, disruption detection, agent orchestration, statistical prediction, discrete-event simulation, constrained optimization, robustness verification, governance/approval, and observability) plus a React dashboard. Early microservice decomposition would introduce distributed-transaction failure modes, RPC serialization overhead, and DevOps complexity before core mathematical models and benchmarks are validated.

## Decision
1. **Deploy as a single modular monolith** in Python 3.12 (`FastAPI` + `SQLAlchemy` + `Alembic` + `PostgreSQL`) with strict internal package boundaries (`domain`, `integrations`, `graph`, `prediction`, `simulation`, `optimization`, `robustness`, `agents`, `governance`, `persistence`, `api`).
2. **Enforce clean dependency direction:** Domain models (`Pydantic v2`) sit at the center; mathematical engines (`optimization`, `simulation`, `robustness`) depend only on domain schemas and NumPy/SciPy/OR-Tools/SimPy—never on LLM frameworks or HTTP layers.
3. **Defer optional heavy infrastructure** (Neo4j, PyTorch Geometric GNNs, distributed workers, LangGraph multi-agent graphs) until Phase 2–7 baselines prove a concrete bottleneck or accuracy gap.
4. **Frontend stack:** React + TypeScript + Vite using `@ui5/webcomponents-react` (Apache-2.0) for SAP Fiori visual compatibility without locking backend logic into Node.js.

## Consequences
- **Positive:** Single-command reproducible experiments, strong transactional consistency for audit trails and approvals, easy profiling, fast local iteration within 14 GiB RAM.
- **Negative:** Long-running Monte Carlo simulations or large MILPs share the backend process unless run via bounded worker pools (`ProcessPoolExecutor` / async task queue) later in Phase 3+.
- **Reversibility:** Strict module interfaces allow extracting `simulation` or `optimization` into worker processes later without rewriting domain or API contracts.

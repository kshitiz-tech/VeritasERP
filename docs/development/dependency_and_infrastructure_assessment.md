# Dependency, Licensing & Infrastructure Assessment

**Phase 0 Deliverable 5** | **Environment Audited:** Local Linux Workstation (`2026-12-16`)

---

## 1. Local Workstation Audit (Observed Tool Output)

| Resource | Observed Status | Assessment & Implication for VeritasERP |
| :--- | :--- | :--- |
| **OS / Kernel** | Linux x86_64 (`6.x/7.x` Ubuntu 24.04 family) | Standard Linux developer target; full Python/Node/Docker tooling compatibility. |
| **CPU** | 16 logical CPUs (AMD Ryzen 7 8840HS) | Strong multi-core CPU performance for MILP solves, SimPy Monte Carlo rollouts, and parallel benchmarks. |
| **Memory** | 14 GiB RAM (+ 30 GiB swap) | Sufficient for Python backend + Vite frontend + PostgreSQL + small/medium MILPs/simulations; **insufficient** for legacy 32 GiB SAP ABAP Docker containers. |
| **Disk** | 48 GiB free on `/home/bit_offended/Projects/SAP` | Adequate for codebase, virtualenvs, and BPI 2019 (~few hundred MB–GB), provided large model checkpoints / duplicated venvs are avoided. |
| **Python & `uv`** | Python `3.12.3`, `uv 0.9.9`, `pip 24.0` | Ideal fast reproducible lockfile workflow (`uv venv`, `uv sync`, pinned `uv.lock`). |
| **Node.js & `npm`** | Node `v20.20.2`, `npm 10.8.2` | Compatible with Vite, TypeScript, and `@ui5/webcomponents-react`. |
| **Git & GitHub CLI** | `git 2.43.0`, `gh` installed | Note: workspace is not yet initialized as a git repository (`git init` recommended at start of Phase 1). |
| **Docker / Postgres** | Docker `29.1.3` + Compose `2.40.3` installed; **daemon unreachable in current sandbox** (`unreachable_or_permission_denied`); `psql` not installed globally | Container workflows cannot execute from inside the restricted session unless Docker socket permissions are active on the host shell. Local dev/CI should support both `docker compose` PostgreSQL (host shell / GitHub Actions) AND a clean local Postgres / test-runner setup. |
| **Quality Tools (`ruff`, `mypy`, `pytest`)** | Not installed globally | Will be installed and pinned inside project `.venv` via `uv` in Phase 1. |
| **GPU Acceleration** | CPU-only default (Radeon 780M iGPU; no discrete NVIDIA GPU reported) | Aligns with Section 20 requirement: CPU-compatible by default; optional PyTorch/PyG experiments run on CPU or optional external GPU. |

---

## 2. Dependency Compatibility & Licensing Audit

Every proposed dependency was checked for **Python 3.12 compatibility** and **open-source license compatibility** (assuming an **Apache-2.0** project license):

| Category | Package | License | Python 3.12 Support | Status & Notes |
| :--- | :--- | :--- | :--- | :--- |
| **Web / API** | `fastapi`, `uvicorn` | MIT / BSD-3 | Yes | Core REST/WebSocket API layer. |
| **Validation / Config** | `pydantic` (v2), `pydantic-settings` | MIT | Yes | Strict runtime validation & settings (`v2` only; avoid `v1`). |
| **HTTP / SAP Client** | `httpx`, `tenacity` | BSD-3 / Apache-2.0 | Yes | Async OData V2 & V4 client with retries; preferred over V2-only `pyodata`. |
| **Persistence** | `sqlalchemy` (2.x), `alembic`, `psycopg[binary]` / `asyncpg` | MIT / MIT / LGPL-3.0 (`psycopg`) & Apache-2.0 (`asyncpg`) | Yes | `psycopg` supports synchronous Alembic migrations (`LGPL-3.0-only`, weak-copyleft dynamically imported) and async; `asyncpg` offers permissive Apache-2.0 high-throughput async DB access for FastAPI. |
| **Graph** | `networkx` | BSD-3-Clause | Yes (>= 3.2) | Primary knowledge graph engine for Phase 2–6. |
| **Optimization** | `ortools`, `scipy` | Apache-2.0 / BSD-3 | Yes | MILP (`HiGHS` via SciPy or `CP-SAT`/`SCIP` via OR-Tools); verify OR-Tools wheel size & solver defaults in Phase 1/3. |
| **Simulation** | `simpy` | MIT | Yes | Pure-Python discrete-event supply-chain simulation. |
| **Statistical ML** | `numpy`, `pandas`, `scikit-learn` | BSD-3-Clause | Yes | Baseline forecasting, quantile regression, calibration diagnostics. |
| **Deep Learning / GNN (Optional)** | `torch`, `torch-geometric` | BSD-3 / MIT | Yes | Optional `[ml-gpu]` / `[gnn]` extra; keep CPU wheels lightweight (`--extra-index-url` CPU) so core installs stay small. |
| **Process Mining (Isolated Extra)** | `pm4py` | **GNU AGPL-3.0** | Yes | **CRITICAL LICENSE FLAG:** Copyleft network license! Per ADR-0003, isolate in `[project.optional-dependencies].process-mining` and offline CLI analytics only; never import in core FastAPI server unless project adopts AGPL-3.0. |
| **Agent / LLM (Optional)** | `langgraph` (MIT), provider-agnostic SDKs (`openai`/`anthropic` or `httpx`) | MIT | Yes | Keep LLM providers behind an abstract `LLMClient` interface so deterministic pipelines work with zero LLM packages/keys. |
| **Observability** | `opentelemetry-api`, `opentelemetry-sdk`, `structlog` | Apache-2.0 / MIT | Yes | Structured JSON logging + trace spans per decision pipeline run. |
| **Dev / QA** | `pytest`, `pytest-asyncio`, `ruff`, `mypy`, `respx` | MIT | Yes | `respx` cleanly mocks `httpx` SAP endpoints for deterministic contract tests. |
| **Frontend** | `react`, `typescript`, `vite`, `@ui5/webcomponents-react` | MIT / Apache-2.0 | N/A (Node 20) | Restrained SAP Fiori-consistent enterprise UI; pair with lightweight graph/chart libs (`cytoscape` or `@xyflow/react`, `recharts` / `echarts`). |

---

## 3. Database & Reproducibility Infrastructure Plan

### 3.1 PostgreSQL & Migrations Strategy
- **Production / Standard Dev:** PostgreSQL 16 via `docker-compose.yml` (executed on host shell / CI) with `alembic` migrations as the single source of truth for schema evolution.
- **Sandbox / Zero-Docker Dev Fallback:** Because Docker daemon access may be restricted in sandboxed agent runs, persistence tests will separate:
  1. **Fast Repository/Domain Unit Tests:** SQLAlchemy models validated cleanly, plus integration test fixtures targeting real PostgreSQL when `VERITAS_TEST_DATABASE_URL` is configured (and in GitHub Actions PostgreSQL service container).
  2. **Explicit Database Parity Rule:** Never rely silently on SQLite behavior for PostgreSQL-specific JSONB/locking semantics—document when tests run against an in-memory fallback vs. real PostgreSQL.

### 3.2 Reproducible Environment & CI/CD Pipeline
- **Backend dependency lock:** `pyproject.toml` + `uv.lock` pinned to exact compatible minor/patch versions.
- **Frontend dependency lock:** `frontend/package-lock.json`.
- **GitHub Actions CI (Phase 1+):**
  - Job 1: Python `ruff check`, `ruff format --check`, `mypy`, `pytest tests/unit tests/security` (with PostgreSQL service container for persistence migration tests).
  - Job 2: Recorded SAP OData contract fixture tests (always run) + opt-in live SAP Sandbox smoke test (`workflow_dispatch` / secret-gated).
  - Job 3: Frontend `npm ci`, `tsc --noEmit`, `npm run build`, unit/component checks.

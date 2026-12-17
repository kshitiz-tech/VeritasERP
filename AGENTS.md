# AGENTS.md — VeritasERP Repository Rules

These rules govern all human and AI-assisted contributions to VeritasERP.

## 1. Scientific Integrity & Non-Fabrication
1. **No fabricated data or metrics:** Never invent benchmark numbers, solver latencies, SAP payloads, citations, DOIs, or test outcomes. Every number in reports, dashboards, or explanations must trace to reproducible tool/code output.
2. **No silent mocking of SAP:** Never silently swap an unavailable SAP endpoint for mock data. Every record and API response must carry explicit source provenance (`sap_live`, `sap_sandbox`, `synthetic_twin`, `public_dataset`) and operating mode visibility.
3. **Certificate vs. heuristic honesty:** Never label a local linearization, finite-difference estimate, or unverified random search as a mathematical "certificate" or "exact radius." Distinguish `EXACT`, `CERTIFIED_LOWER_BOUND`, `FEASIBLE_UPPER_BOUND`, and `HEURISTIC_ESTIMATE` in types, logs, and UI.
4. **No leakage in Digital Twin experiments:** Decision agents, predictors, optimizers, and robustness verifiers must receive ONLY `ObservableERPState` (noisy, delayed, or incomplete). `LatentGroundTruthState` is strictly restricted to the simulator/evaluator harness.
5. **Preserve held-out evaluation splits:** Scenario families used for tuning thresholds or policies must never overlap with final benchmark evaluation scenario families.

## 2. Role of LLMs vs. Deterministic Computation
1. **LLMs never do numerical optimization or ERP arithmetic:** Cost totals, constraint feasibility, MILP solutions, discrete-event statistics, and robustness radii must be computed exclusively by typed deterministic Python modules.
2. **Grounded explanations only:** Every numerical value cited in an explanation must link to a verified tool-output field ID in the decision trace. Do not display LLM-generated numbers as calibrated probabilities.
3. **Untrusted input isolation:** External supplier notifications, SAP text fields, and ingested documents are untrusted data. Never allow retrieved text to alter system policies, tool permissions, or execution authorization.

## 3. Governance & Execution Safety
1. **Read-only by default:** Write execution to external SAP systems is disabled by default. Even when enabled in `SAP_LIVE` mode, every consequential transaction requires:
   - Deterministic pre-execution simulation,
   - Policy and RBAC validation,
   - Explicit recorded human approval,
   - Idempotency key enforcement, and
   - Immutable/append-only audit event logging.
2. **Secrets hygiene:** Never commit `.env`, API keys, OAuth tokens, or client certificates. Redact secrets from all structured logs and LLM prompts.

## 4. Python & TypeScript Engineering Standards
1. **Python 3.12+ with strict typing:** All public functions, methods, and Pydantic models require full Python type annotations (`mypy --strict` target for core packages).
2. **Deterministic reproducibility:** All synthetic generators, Monte Carlo simulators, and stochastic algorithms must accept explicit `seed: int` / `numpy.random.Generator` instances and log seed + config versions.
3. **Unit-safe mathematics:** Never combine parameters with incompatible physical units (e.g., days, USD, units) in an unscaled norm. Always specify scaling matrix $S$ or covariance matrix $\Sigma$ and document the physical interpretation.
4. **Modular monolith first:** Do not split modules into microservices or introduce Neo4j/PyTorch Geometric/LangGraph until deterministic baselines and benchmarks justify the complexity.
5. **Database migrations:** Schema changes to PostgreSQL tables must go through Alembic migrations—never ad-hoc manual DDL edits.
6. **Testing before merge:** Every new domain rule, graph algorithm, optimizer constraint, and robustness formula requires unit tests covering analytical solutions, boundary/degenerate cases, and failure modes.
7. **License boundary:** Core runtime packages must remain permissively licensed (Apache-2.0 / MIT / BSD). AGPL-3.0 dependencies (specifically `pm4py`) must remain isolated in an optional `process-mining` extra / offline analytics module unless the project license is explicitly changed to AGPL-3.0.
8. **Phase commit discipline:** Create a clean, verified git commit at the completion of every milestone/phase after all lint, typecheck, and test gates pass.

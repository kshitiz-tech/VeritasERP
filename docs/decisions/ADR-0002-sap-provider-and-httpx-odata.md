# ADR-0002: Provider-Independent SAP Integration via Async `httpx` + Pydantic v2

- **Status:** Accepted (Phase 0)
- **Date:** 2026-12-16

## Context
VeritasERP must ingest SAP S/4HANA data across Business Partner, Product, Purchase Order, Material Stock, Sales Order, Production Order, Bill of Materials, and Purchasing Info Record services, while remaining fully operational offline without SAP credentials. SAP provides `SAP/python-pyodata` (Apache-2.0) and `SAP/cloud-sdk-python` / `SAP/ai-sdk-python`, while SAP S/4HANA Cloud exposes both legacy OData V2 (`API_*`) and modern OData V4 (`CE_*`) endpoints.

## Investigation Findings
1. `SAP/python-pyodata` supports **OData V2 only** (`d.results` wrapper assumptions; V4 support remains unmerged in stable releases) and is synchronous.
2. `SAP/cloud-sdk-python` / `SAP/ai-sdk-python` focus on BTP service bindings, IAS JWT handling, and SAP AI Core / Generative AI Hub—not S/4HANA OData entity retrieval.
3. The SAP Business Accelerator Hub sandbox (`sandbox.api.sap.com`) is strictly read-only (`GET`) and rate-limited.

## Decision
Implement an explicit `ERPDataProvider` protocol with four implementations (`SyntheticERPProvider`, `SAPSandboxProvider`, `SAPLiveProvider`, `PublicDatasetProvider`) using **`httpx` (BSD-3-Clause) + Pydantic v2 (MIT)** as the OData V2 & V4 transport layer:
- Normalize both OData V2 (`d` / `d.results` / `__next`) and OData V4 (`value` / `@odata.nextLink`) envelopes in a thin shared pagination/parser helper.
- Handle `APIKey` auth (`SAPSandboxProvider`), OAuth2 + `x-csrf-token: Fetch` (`SAPLiveProvider`), client-side rate limiting, exponential backoff, and per-field `SourceProvenance` metadata.
- Keep `pyodata` out of core runtime dependencies unless EDMX metadata introspection of a complex custom V2 service is specifically needed later.

## Consequences
- **Positive:** Unified async client for both OData V2 and V4; explicit schema validation at the network boundary; zero blocking I/O; clean offline replay via HTTP fixtures.
- **Negative:** Requires writing explicit Pydantic DTOs and OData query builders for the ~8 target S/4HANA services rather than auto-generating Python clients from `$metadata`. (Given only 8 scoped services, explicit typed DTOs are safer and cleaner anyway.)

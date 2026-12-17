# SAP Integration Feasibility Assessment

**Phase 0 Deliverable 1** | **Status:** Verified via official SAP documentation & developer ecosystem search (December 2026)

## 1. Executive Summary

An individual developer without a paid SAP enterprise or partner license **can** access real SAP S/4HANA Cloud OData API schemas and execute **read-only (`GET`) queries** against shared SAP demo data via the **SAP Business Accelerator Hub Sandbox** (`https://sandbox.api.sap.com/s4hanacloud/...`) using a free SAP Universal ID personal `APIKey`. Additionally, a **90-day free SAP BTP Trial** provides access to SAP Business Technology Platform services (including manually provisioned SAP Integration Suite trial components).

However, **three hard boundaries** prevent relying on free/trial SAP services as a full read/write ERP testbed:
1. **No persistent transactional writes (`POST`/`PUT`/`PATCH`/`DELETE`)** are supported on the SAP Business Accelerator Hub Sandbox (`403`/`405`/non-persisted mock), and shared S/4HANA Cloud Public Edition trial tenants restrict administrative Communication Arrangement setup (`SAP_COM_*`) needed for authenticated inbound write APIs.
2. **Downloadable local ABAP/S/4HANA Docker trials are no longer officially distributed** (SAP discontinued new distributions of the ABAP Cloud Developer Trial container, and legacy images require 32+ GiB RAM—exceeding this workstation's 14 GiB RAM).
3. **Full enterprise SAP Joule Studio** agent/skill provisioning requires an SAP BTP Enterprise account and commercial entitlements rather than a standard open BTP Trial.

**Architectural Conclusion:** VeritasERP is feasible and realistic by designing a **provider-independent `ERPDataProvider` boundary** supporting `SAPSandboxProvider` (live schema & read-only real SAP OData validation), `SyntheticERPProvider` (default reproducible full read/write digital twin), `PublicDatasetProvider` (event-log/process-mining benchmarks), and `SAPLiveProvider` (production-shaped OData V2/V4 + CSRF + OAuth2 client ready for enterprise tenants).

---

## 2. Accessibility Audit of SAP Services for Individual Developers

| SAP Resource / Service | Free Access Without Enterprise License? | Capabilities Available to Individual Developer | Verified Limitations & Constraints |
| :--- | :--- | :--- | :--- |
| **SAP Business Accelerator Hub (`api.sap.com`)** | **Yes** (free SAP Universal ID) | Full OpenAPI/OData metadata, `$metadata` EDMX specs, browser "Try Out", personal `APIKey` for `sandbox.api.sap.com` | **Strictly read-only (`GET` only)**; shared transient demo data; strict per-key rate limiting (`429` throttling); no custom master-data setup or stateful transactions. |
| **SAP S/4HANA Cloud Public Edition Trial** | **Limited** (14–30 day shared trial) | Fiori UI exploration of standard business roles and sample data | Shared multi-tenant isolation locks *Communication Systems / Communication Arrangements*; custom inbound OData write integration is generally blocked. |
| **SAP BTP Trial** | **Yes** (90-day trial, free) | Subaccount with ~30+ trial entitlements (Cloud Foundry, HANA Cloud trial, AI Core/Build previews) | Must log in every 30 days or suspended; wiped permanently after 90 days; non-productive limits; not renewable indefinitely on the same tenant. |
| **SAP Integration Suite** | **Partial** (in BTP Trial, manual setup) | Cloud Integration & API Management evaluation on trial subaccount | Automated BTP "Boosters" are often unavailable in trial; requires manual Service Marketplace subscription and `Integration_Provisioner` role assignment; expires with 90-day BTP Trial. |
| **SAP Joule / Joule Studio** | **Limited / Mostly No** | Promotional "Joule for Developers" previews inside SAP Build / SAP Build Code trials (periodic) | Full **Joule Studio** custom skill/agent building requires an SAP BTP **Enterprise** account with explicit Joule + Build + IAS entitlements. |
| **SAP Cloud SDK (Java / JS)** | **Yes** (Open Source) | Mature type-safe OData V2/V4 & OpenAPI clients, destination abstraction, Resilience4j | Targets JVM or Node.js/TypeScript runtimes—not VeritasERP's Python scientific/optimization backend. |
| **SAP Cloud SDK for Python & SAP AI SDK** (`SAP/cloud-sdk-python`, `SAP/ai-sdk-python`) | **Yes** (Open Source) | BTP service bindings, JWT/IAS parsing, Destination config, AI Core / Generative AI Hub client | Focused on BTP platform plumbing & AI Core—does **not** provide an S/4HANA OData V2/V4 typed domain client. |
| **PyOData** (`SAP/python-pyodata`, Apache-2.0) | **Yes** (Open Source) | Python OData client with EDMX metadata parsing | **OData V2 only** (`'d'` wrapper assumption); fails on newer S/4HANA OData V4 (`CE_*`) services where OData V4 issue #39 remains unmerged for stable releases. |
| **Local SAP CAP (`@sap/cds`) Mock** | **Yes** (Free `@sap/cds-dk` via Node.js) | Instant local OData V2/V4 server backed by SQLite in minimal RAM | Useful for local OData protocol & schema contract tests if paired with SAP CSN/EDMX definitions, though it models service contracts rather than S/4HANA MRP business logic. |
| **ABAP Cloud Developer Trial (Docker)** | **No** (Discontinued & HW-blocked) | Legacy community archives only | SAP discontinued new Docker Hub/CAL distributions; legacy images require 32+ GiB RAM (local host has 14 GiB). |

---

## 3. Target SAP S/4HANA Domain APIs Audit

VeritasERP's procurement and supply-chain domain maps directly to the following documented SAP S/4HANA Cloud APIs:

| VeritasERP Concept | Primary SAP S/4HANA API | Protocol | Sandbox Base Path Pattern (`/s4hanacloud/sap/opu/...`) | Key Entities / Navigation | Sandbox Support & Critical Notes |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **Supplier & Customer** | `API_BUSINESS_PARTNER` | OData V2 (A2X) | `odata/sap/API_BUSINESS_PARTNER` | `A_BusinessPartner`, `A_BusinessPartnerAddress`, `A_BPSupplier`, `A_BPCustomer` | Read (`GET`) available in sandbox; live tenant requires Comm. Scenario `SAP_COM_0008`. |
| **Material / Product Master** | `API_PRODUCT_SRV` | OData V2 (A2X) | `odata/sap/API_PRODUCT_SRV` | `A_Product`, `A_ProductDescription`, `A_ProductPlant`, `A_ProductPlantProcurement`, `A_ProductValuation` | Read (`GET`) available in sandbox; supports `$batch` in live systems. |
| **Purchase Order & Schedule Lines** | `API_PURCHASEORDER_PROCESS_SRV` (V2) / `CE_PURCHASEORDER_0001` (V4) | OData V2 & V4 | `odata/sap/API_PURCHASEORDER_PROCESS_SRV` or `odata4/.../ce_purchaseorder_0001/...` | `A_PurchaseOrder`, `A_PurchaseOrderItem`, `A_PurchaseOrderScheduleLine`, `A_PurchaseOrderItemConfirmation` | Read (`GET` with `$expand=to_PurchaseOrderItem`) in sandbox. SAP recommends OData V4 (`CE_PURCHASEORDER_0001`) for new integrations; V2 remains widely deployed. |
| **Inventory / Material Stock** | `API_MATERIAL_STOCK_SRV` | OData V2 | `odata/sap/API_MATERIAL_STOCK_SRV` | `A_MaterialStock`, `A_MatlStkInAcctMod` | **Read-only by design** even in live S/4HANA (`InventoryStockType='01'` = unrestricted); stock changes happen via Material Document APIs. Must URL-encode `+` as `%2B` in material IDs. |
| **Sales Order & Delivery Dates** | `API_SALES_ORDER_SRV` (V2) / `CE_SALESORDER_0001` (V4) | OData V2 & V4 | `odata/sap/API_SALES_ORDER_SRV` or OData V4 path | `A_SalesOrder`, `A_SalesOrderItem` (`to_Item`), schedule lines | Read (`GET`) available in sandbox; write operations require live tenant + CSRF token. |
| **Production Order** | `API_PRODUCTION_ORDER_2_SRV` | OData V2 | `odata/sap/API_PRODUCTION_ORDER_2_SRV` | Production order header, components, operations, statuses, PRTs | Read (`GET`) available in sandbox; status transitions (release, close) require live tenant. |
| **Bill of Materials (BOM)** | `API_BILL_OF_MATERIAL_SRV` (also V2/Order BOM variants) | OData V2 | `odata/sap/API_BILL_OF_MATERIAL_SRV` | BOM headers, components/items, alternatives, change numbers | Read (`GET`) available in sandbox; direct `DELETE` often restricted in S/4HANA (status flags used instead); auth object `C_STUE_BER`. |
| **Purchasing Info Record (Supplier Pricing / Lead Time)** | `API_INFORECORD_PROCESS_SRV` | OData V2 | `odata/sap/API_INFORECORD_PROCESS_SRV` | Purchasing info record general, purchasing org data (prices, planned delivery time, MOQ) | Read (`GET`) available on Business Accelerator Hub for supplier-material terms; fallback to synthetic/defaults if sandbox record sparse. |

### Crucial Data Completeness Observation on SAP Sandbox
Shared sandbox tenants (`sandbox.api.sap.com`) contain **generic, inconsistently linked demo records** created for API documentation examples—they do **not** guarantee referential closure across a full manufacturing graph (for example, a `PurchaseOrder`'s material might not have a matching complete `BillOfMaterials` explosion AND `ProductionOrder` AND `SalesOrder` linking end-to-end in the sandbox dataset). Therefore:
- `SAPSandboxProvider` validates **real protocol compliance, OData V2/V4 payload parsing, pagination, error handling, and authentic SAP master/transactional objects**.
- End-to-end graph reasoning, optimization, simulation, and reproducible research experiments require **`SyntheticERPProvider`** (or an explicitly labeled hybrid mode that enriches retrieved SAP objects with deterministic digital-twin parameters while tagging provenance per field).

---

## 4. Provider-Independent Integration Architecture

Because Python needs **both OData V2 and OData V4** support (`API_*` and `CE_*`), and `SAP/python-pyodata` supports only OData V2, VeritasERP will implement a clean async OData transport built directly on **`httpx` + Pydantic v2** behind an abstract provider interface (`ERPDataProvider`).

### Provider Implementations

1. **`SAPSandboxProvider`**
   - Auth: `APIKey` header from `SAP_SANDBOX_API_KEY` environment variable (never committed).
   - Capabilities: `read_only = True`, supports OData V2 (`d.results`, `__next`) and OData V4 (`value`, `@odata.nextLink`), query `$top`/`$skip`/`$filter`/`$expand`, exponential backoff with jitter on HTTP `429`/`5xx`, configurable timeouts, schema validation via Pydantic.
   - Write policy: Explicitly raises `ReadOnlyProviderError` and records blocked/simulated fallback when `dry_run=False`.
2. **`SAPLiveProvider`**
   - Auth: OAuth 2.0 Client Credentials / BTP Destination or Basic Auth via environment/secret manager, plus automatic **`x-csrf-token: Fetch`** preflight caching for write calls (`POST`/`PATCH`) with session cookies.
   - Write policy: Disabled unless `VERITAS_ALLOW_SAP_WRITES=true` **and** a valid signed `ApprovalDecision` + idempotency key accompany the `ExecutionCommand`.
3. **`SyntheticERPProvider`**
   - Backed by the seeded Digital Twin (`ObservableERPState`), exposing the exact same normalized Pydantic domain objects (`Supplier`, `Material`, `PurchaseOrder`, etc.) with provenance `source="synthetic_twin"`.
4. **`PublicDatasetProvider`**
   - Ingests public event logs (e.g., BPI Challenge 2019 XES/CSV under CC BY 4.0) into normalized `PurchaseOrder` / `AuditEvent` timelines while explicitly setting `capability_flags` (e.g., `has_bom=False`, `has_warehouse_stock=False`) so downstream components never pretend incomplete logs contain full ERP state.

### Required Cross-Cutting Controls
- **Pagination:** Transparent cursor/page iterator honoring `$top` caps to avoid accidental bulk scraping or sandbox throttling.
- **Rate Limiting:** Token-bucket client-side limiter (e.g., configurable requests/sec for `sandbox.api.sap.com`) + `Retry-After` header support.
- **Provenance Tagging:** Every normalized domain record carries `provenance: SourceProvenance(provider_type, system_id, endpoint, retrieved_at, raw_record_hash, is_simulated)`.
- **Offline Resilience:** Integration tests for `SAPSandboxProvider` are split into:
  - *Deterministic recorded-cassette contract tests* (using sanitized real OData JSON fixtures in CI with zero network required), and
  - *Opt-in live sandbox verification tests* (`@pytest.mark.sap_sandbox`, skipped automatically unless `SAP_SANDBOX_API_KEY` is provided).

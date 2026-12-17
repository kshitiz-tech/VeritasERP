"""Offline SAP OData V2/V4 contract tests and provider governance checks."""

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import pytest
import respx
from backend.core.config import Settings
from backend.core.exceptions import (
    GovernanceViolationError,
    ProviderAuthError,
    ProviderError,
    ProviderRateLimitError,
    ProviderSchemaError,
    ReadOnlyProviderError,
)
from backend.domain.common import (
    ApprovalStatus,
    MoneyAmount,
    OperatingMode,
    SourceProvenance,
    SourceSystemType,
)
from backend.domain.decisions import ApprovalRequest, BusinessAction
from backend.integrations.sap.live_provider import PublicDatasetProvider, SAPLiveProvider
from backend.integrations.sap.odata import encode_odata_literal
from backend.integrations.sap.sandbox_provider import SAPSandboxProvider
from backend.integrations.sap.synthetic_provider import SyntheticERPProvider
from backend.simulation.digital_twin import generate_synthetic_twin, load_twin_config

FIXTURE_DIR = Path(__file__).resolve().parents[1] / "fixtures" / "sap"


def _load_fixture(name: str) -> dict[str, object]:
    return json.loads((FIXTURE_DIR / name).read_text(encoding="utf-8"))  # type: ignore[no-any-return]


def _sandbox_settings() -> Settings:
    return Settings(
        veritas_operating_mode=OperatingMode.SAP_SANDBOX,
        sap_sandbox_base_url="https://sandbox.api.sap.com/s4hanacloud",
        sap_sandbox_api_key="test-sandbox-key",  # type: ignore[arg-type]
        sap_sandbox_rate_limit_rps=20.0,
    )


@pytest.mark.unit
@respx.mock
async def test_sap_sandbox_paginated_suppliers_and_materials() -> None:
    bp_base = (
        "https://sandbox.api.sap.com/s4hanacloud"
        "/sap/opu/odata/sap/API_BUSINESS_PARTNER/A_BusinessPartner"
    )
    respx.get(bp_base, params={"$skiptoken": "1"}).mock(
        return_value=httpx.Response(200, json=_load_fixture("business_partner_page2.json"))
    )
    respx.get(
        bp_base,
        params={
            "$top": "10",
            "$format": "json",
            "$filter": "BusinessPartnerCategory eq '2'",
        },
    ).mock(return_value=httpx.Response(200, json=_load_fixture("business_partner_page1.json")))
    respx.get(
        "https://sandbox.api.sap.com/s4hanacloud/sap/opu/odata/sap/API_PRODUCT_SRV/A_Product"
    ).mock(return_value=httpx.Response(200, json=_load_fixture("product_v2.json")))

    provider = SAPSandboxProvider(settings=_sandbox_settings())
    try:
        suppliers = await provider.get_suppliers(limit=10)
        materials = await provider.get_materials(limit=10)
    finally:
        await provider.aclose()

    assert [s.id for s in suppliers] == ["1003000", "1003001"]
    assert all(s.provenance.source_type == SourceSystemType.SAP_SANDBOX for s in suppliers)
    assert all(s.provenance.is_simulated is False for s in suppliers)
    assert all(s.provenance.raw_record_hash is not None for s in suppliers)
    assert materials[0].id == "TG-17"
    assert materials[0].is_critical is True


@pytest.mark.unit
@respx.mock
async def test_sap_sandbox_odata_v2_and_v4_purchase_orders_and_stock() -> None:
    respx.get(
        "https://sandbox.api.sap.com/s4hanacloud/sap/opu/odata/sap/API_PURCHASEORDER_PROCESS_SRV/A_PurchaseOrder"
    ).mock(return_value=httpx.Response(200, json=_load_fixture("purchase_order_v2.json")))
    respx.get(
        "https://sandbox.api.sap.com/s4hanacloud/sap/opu/odata4/sap/api_purchaseorder_2/srvd_a2x/sap/purchaseorder/0001/PurchaseOrder"
    ).mock(return_value=httpx.Response(200, json=_load_fixture("purchase_order_v4.json")))
    respx.get(
        "https://sandbox.api.sap.com/s4hanacloud/sap/opu/odata/sap/API_MATERIAL_STOCK_SRV/A_MatlStkInAcctMod"
    ).mock(return_value=httpx.Response(200, json=_load_fixture("material_stock_v2.json")))

    v2_provider = SAPSandboxProvider(settings=_sandbox_settings(), use_v4_orders=False)
    v4_provider = SAPSandboxProvider(settings=_sandbox_settings(), use_v4_orders=True)
    try:
        po_v2 = await v2_provider.get_purchase_orders(limit=5)
        stock = await v2_provider.get_inventory_records(limit=5)
        po_v4 = await v4_provider.get_purchase_orders(limit=5)
    finally:
        await v2_provider.aclose()
        await v4_provider.aclose()

    assert po_v2[0].id == "4500100268"
    assert po_v2[0].total_amount == pytest.approx(120 * 48.5)
    assert po_v2[0].items[0].expected_delivery_date.year == 2026
    assert po_v4[0].id == "4500100999"
    assert po_v4[0].items[0].material_id == "MAT+01"
    assert stock[0].unrestricted_available == 240.0
    assert encode_odata_literal("MAT+01") == "MAT%2B01"


@pytest.mark.unit
@respx.mock
async def test_sap_sandbox_error_handling_and_readonly_gate() -> None:
    # 429 rate limit exhausts retries -> ProviderRateLimitError
    respx.get(
        "https://sandbox.api.sap.com/s4hanacloud/sap/opu/odata/sap/API_BUSINESS_PARTNER/A_BusinessPartner"
    ).mock(return_value=httpx.Response(429, text="Rate limit exceeded"))

    # Malformed payload -> ProviderSchemaError
    respx.get(
        "https://sandbox.api.sap.com/s4hanacloud/sap/opu/odata/sap/API_PRODUCT_SRV/A_Product"
    ).mock(return_value=httpx.Response(200, json={"unexpected": []}))

    # 401 -> ProviderAuthError
    respx.get(
        "https://sandbox.api.sap.com/s4hanacloud/sap/opu/odata/sap/API_MATERIAL_STOCK_SRV/A_MatlStkInAcctMod"
    ).mock(return_value=httpx.Response(401, text="Invalid APIKey"))

    provider = SAPSandboxProvider(settings=_sandbox_settings())
    try:
        with pytest.raises(ProviderRateLimitError):
            await provider.get_suppliers(limit=1)
        with pytest.raises(ProviderSchemaError):
            await provider.get_materials(limit=1)
        with pytest.raises(ProviderAuthError):
            await provider.get_inventory_records(limit=1)

        action = BusinessAction(
            id="ACT-1",
            action_type="CREATE_PO",
            title="Test write block",
            provenance=SourceProvenance(
                source_type=SourceSystemType.SYNTHETIC_TWIN,
                system_id="twin",
                endpoint="synthetic://test",
                is_simulated=True,
            ),
        )
        with pytest.raises(ReadOnlyProviderError):
            await provider.execute_action(action, dry_run=False)
    finally:
        await provider.aclose()


@pytest.mark.unit
async def test_governance_gates_across_providers() -> None:
    prov = SourceProvenance(
        source_type=SourceSystemType.SYNTHETIC_TWIN,
        system_id="twin",
        endpoint="synthetic://test",
        is_simulated=True,
    )
    action = BusinessAction(
        id="ACT-WRITE",
        action_type="SWITCH_SUPPLIER",
        title="Switch supplier",
        provenance=prov,
    )
    now = datetime(2026, 1, 1, tzinfo=UTC)
    approval = ApprovalRequest(
        id="APP-1",
        decision_id="DEC-1",
        required_role="MANAGER",
        requested_by="agent",
        status=ApprovalStatus.APPROVED,
        rationale="Approved",
        financial_exposure=MoneyAmount(amount=1000.0),
        created_at=now,
        expires_at=now + timedelta(days=1),
        decided_by="user-1",
        decided_at=now,
    )

    # SyntheticERPProvider rejects non-dry-run without approval or idempotency key
    twin = generate_synthetic_twin(load_twin_config("small_v1"), seed=1)
    syn_provider = SyntheticERPProvider(twin.observable_state)
    with pytest.raises(GovernanceViolationError):
        await syn_provider.execute_action(
            action, approval=None, idempotency_key="k1", dry_run=False
        )
    with pytest.raises(GovernanceViolationError):
        await syn_provider.execute_action(
            action, approval=approval, idempotency_key=None, dry_run=False
        )
    res1 = await syn_provider.execute_action(
        action, approval=approval, idempotency_key="idem-1", dry_run=False
    )
    res2 = await syn_provider.execute_action(
        action, approval=approval, idempotency_key="idem-1", dry_run=False
    )
    assert res1 == res2

    # SAPLiveProvider disables writes by default
    live = SAPLiveProvider(
        settings=Settings(
            veritas_operating_mode=OperatingMode.SAP_LIVE,
            sap_live_base_url="https://my-s4hana.example.com",
            veritas_allow_sap_writes=False,
        )
    )
    with pytest.raises(GovernanceViolationError):
        await live.execute_action(
            action, approval=approval, idempotency_key="idem-1", dry_run=False
        )

    # PublicDatasetProvider rejects unsupported domains instead of silently mocking
    public = PublicDatasetProvider()
    assert public.capabilities.has_inventory is False
    with pytest.raises(ProviderError):
        await public.get_inventory_records()


@pytest.mark.unit
@respx.mock
async def test_sap_sales_production_bom_and_csrf_transport() -> None:
    from backend.integrations.sap.odata import SAPODataClient

    respx.get(
        "https://sandbox.api.sap.com/s4hanacloud/sap/opu/odata/sap/API_SALES_ORDER_SRV/A_SalesOrder"
    ).mock(
        return_value=httpx.Response(
            200,
            json={
                "d": {
                    "results": [
                        {
                            "SalesOrder": "100001",
                            "SoldToParty": "CUST-01",
                            "TransactionCurrency": "USD",
                            "RequestedDeliveryDate": "2026-02-01T00:00:00Z",
                            "to_Item": {
                                "results": [
                                    {
                                        "Material": "FG-100",
                                        "RequestedQuantity": "50",
                                        "RequestedQuantityUnit": "EA",
                                        "NetAmount": "25000",
                                    }
                                ]
                            },
                        }
                    ]
                }
            },
        )
    )
    respx.get(
        "https://sandbox.api.sap.com/s4hanacloud/sap/opu/odata/sap/API_PRODUCTION_ORDER_2_SRV/A_ProductionOrder_2"
    ).mock(
        return_value=httpx.Response(
            200,
            json={
                "d": {
                    "results": [
                        {
                            "ManufacturingOrder": "100400",
                            "Material": "FG-100",
                            "ProductionPlant": "1010",
                            "TotalQuantity": "50",
                            "ProductionUnit": "EA",
                            "MfgOrderScheduledStartDate": "2026-01-15T00:00:00Z",
                            "MfgOrderScheduledEndDate": "2026-01-25T00:00:00Z",
                        }
                    ]
                }
            },
        )
    )
    respx.get(
        "https://sandbox.api.sap.com/s4hanacloud/sap/opu/odata/sap/API_BILL_OF_MATERIAL_SRV/MaterialBOMItem"
    ).mock(
        return_value=httpx.Response(
            200,
            json={
                "d": {
                    "results": [
                        {
                            "BillOfMaterial": "BOM-100",
                            "BillOfMaterialItemNodeNumber": "0001",
                            "Material": "FG-100",
                            "BillOfMaterialComponent": "TG-17",
                            "BillOfMaterialItemQuantity": "2",
                            "BillOfMaterialItemUnit": "EA",
                        }
                    ]
                }
            },
        )
    )
    respx.get("https://live.example.com/sap/opu/odata/sap/API_PURCHASEORDER_PROCESS_SRV").mock(
        return_value=httpx.Response(200, headers={"x-csrf-token": "csrf-tok-123"}, json={})
    )
    respx.post(
        "https://live.example.com/sap/opu/odata/sap/API_PURCHASEORDER_PROCESS_SRV/A_PurchaseOrder"
    ).mock(return_value=httpx.Response(201, json={"d": {"PurchaseOrder": "4500999999"}}))

    provider = SAPSandboxProvider(settings=_sandbox_settings())
    try:
        sales_orders = await provider.get_sales_orders(limit=5)
        prod_orders = await provider.get_production_orders(limit=5)
        boms = await provider.get_bills_of_materials(limit=5)
    finally:
        await provider.aclose()

    assert sales_orders[0].id == "100001"
    assert prod_orders[0].id == "100400"
    assert boms[0].component_material_id == "TG-17"

    async with SAPODataClient(base_url="https://live.example.com") as live_client:
        token = await live_client.fetch_csrf_token(
            "/sap/opu/odata/sap/API_PURCHASEORDER_PROCESS_SRV"
        )
        created = await live_client.post_entity(
            "/sap/opu/odata/sap/API_PURCHASEORDER_PROCESS_SRV",
            "A_PurchaseOrder",
            {"Supplier": "1003000"},
        )
    assert token == "csrf-tok-123"
    assert created["d"]["PurchaseOrder"] == "4500999999"

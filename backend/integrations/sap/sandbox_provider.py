"""Read-only SAP Business Accelerator Hub Sandbox provider."""

import httpx

from backend.core.config import Settings, get_settings
from backend.core.exceptions import ProviderAuthError, ReadOnlyProviderError
from backend.core.logging import get_logger
from backend.domain.common import OperatingMode, SourceSystemType
from backend.domain.decisions import ApprovalRequest, BusinessAction
from backend.domain.master_data import InventoryRecord, Material, Supplier
from backend.domain.operations import (
    BillOfMaterials,
    ProductionOrder,
    PurchaseOrder,
    SalesOrder,
)
from backend.integrations.base import ProviderCapabilities
from backend.integrations.sap.mappers import (
    map_bill_of_material,
    map_business_partner_to_supplier,
    map_material_stock,
    map_product_to_material,
    map_production_order,
    map_purchase_order,
    map_sales_order,
)
from backend.integrations.sap.odata import ODataVersion, SAPODataClient

logger = get_logger(__name__)


class SAPSandboxProvider:
    """Read-only ERPDataProvider backed by SAP Business Accelerator Hub Sandbox."""

    def __init__(
        self,
        *,
        settings: Settings | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
        use_v4_orders: bool = False,
    ) -> None:
        cfg = settings or get_settings()
        api_key = cfg.sap_sandbox_api_key
        if api_key is None or not api_key.get_secret_value().strip():
            raise ProviderAuthError("SAP_SANDBOX_API_KEY is required for SAPSandboxProvider")
        self._system_id = "sap_accelerator_hub_sandbox"
        self._use_v4_orders = use_v4_orders
        self._client = SAPODataClient(
            base_url=cfg.sap_sandbox_base_url,
            headers={"APIKey": api_key.get_secret_value().strip()},
            timeout_seconds=cfg.sap_timeout_seconds,
            rate_limit_rps=cfg.sap_sandbox_rate_limit_rps,
            transport=transport,
        )

    @property
    def operating_mode(self) -> OperatingMode:
        return OperatingMode.SAP_SANDBOX

    @property
    def capabilities(self) -> ProviderCapabilities:
        return ProviderCapabilities(
            can_read=True,
            can_write=False,
            has_full_supply_graph=False,
            has_inventory=True,
            has_bom=True,
            has_production_orders=True,
            notes=(
                "Shared SAP Business Accelerator Hub Sandbox is strictly read-only (GET only) "
                "and demo records across APIs may lack referential graph closure."
            ),
        )

    async def aclose(self) -> None:
        """Close underlying async HTTP client."""
        await self._client.aclose()

    async def get_suppliers(self, *, limit: int = 50) -> tuple[Supplier, ...]:
        endpoint = "/sap/opu/odata/sap/API_BUSINESS_PARTNER"
        rows = await self._client.fetch_collection(
            endpoint,
            "A_BusinessPartner",
            version=ODataVersion.V2,
            top=min(limit, 50),
            max_records=limit,
            filter_expr="BusinessPartnerCategory eq '2'",
        )
        return tuple(
            map_business_partner_to_supplier(
                row,
                source_type=SourceSystemType.SAP_SANDBOX,
                system_id=self._system_id,
                endpoint=f"{endpoint}/A_BusinessPartner",
            )
            for row in rows
        )

    async def get_materials(self, *, limit: int = 50) -> tuple[Material, ...]:
        endpoint = "/sap/opu/odata/sap/API_PRODUCT_SRV"
        rows = await self._client.fetch_collection(
            endpoint,
            "A_Product",
            version=ODataVersion.V2,
            top=min(limit, 50),
            max_records=limit,
        )
        return tuple(
            map_product_to_material(
                row,
                source_type=SourceSystemType.SAP_SANDBOX,
                system_id=self._system_id,
                endpoint=f"{endpoint}/A_Product",
            )
            for row in rows
        )

    async def get_purchase_orders(self, *, limit: int = 50) -> tuple[PurchaseOrder, ...]:
        if self._use_v4_orders:
            endpoint = "/sap/opu/odata4/sap/api_purchaseorder_2/srvd_a2x/sap/purchaseorder/0001"
            rows = await self._client.fetch_collection(
                endpoint,
                "PurchaseOrder",
                version=ODataVersion.V4,
                top=min(limit, 50),
                max_records=limit,
                expand=("_PurchaseOrderItem",),
            )
            entity_endpoint = f"{endpoint}/PurchaseOrder"
        else:
            endpoint = "/sap/opu/odata/sap/API_PURCHASEORDER_PROCESS_SRV"
            rows = await self._client.fetch_collection(
                endpoint,
                "A_PurchaseOrder",
                version=ODataVersion.V2,
                top=min(limit, 50),
                max_records=limit,
                expand=("to_PurchaseOrderItem",),
            )
            entity_endpoint = f"{endpoint}/A_PurchaseOrder"
        return tuple(
            map_purchase_order(
                row,
                source_type=SourceSystemType.SAP_SANDBOX,
                system_id=self._system_id,
                endpoint=entity_endpoint,
            )
            for row in rows
        )

    async def get_inventory_records(self, *, limit: int = 50) -> tuple[InventoryRecord, ...]:
        endpoint = "/sap/opu/odata/sap/API_MATERIAL_STOCK_SRV"
        rows = await self._client.fetch_collection(
            endpoint,
            "A_MatlStkInAcctMod",
            version=ODataVersion.V2,
            top=min(limit, 50),
            max_records=limit,
            filter_expr="InventoryStockType eq '01'",
        )
        return tuple(
            map_material_stock(
                row,
                source_type=SourceSystemType.SAP_SANDBOX,
                system_id=self._system_id,
                endpoint=f"{endpoint}/A_MatlStkInAcctMod",
            )
            for row in rows
        )

    async def get_sales_orders(self, *, limit: int = 50) -> tuple[SalesOrder, ...]:
        endpoint = "/sap/opu/odata/sap/API_SALES_ORDER_SRV"
        rows = await self._client.fetch_collection(
            endpoint,
            "A_SalesOrder",
            version=ODataVersion.V2,
            top=min(limit, 50),
            max_records=limit,
            expand=("to_Item",),
        )
        return tuple(
            map_sales_order(
                row,
                source_type=SourceSystemType.SAP_SANDBOX,
                system_id=self._system_id,
                endpoint=f"{endpoint}/A_SalesOrder",
            )
            for row in rows
        )

    async def get_production_orders(self, *, limit: int = 50) -> tuple[ProductionOrder, ...]:
        endpoint = "/sap/opu/odata/sap/API_PRODUCTION_ORDER_2_SRV"
        rows = await self._client.fetch_collection(
            endpoint,
            "A_ProductionOrder_2",
            version=ODataVersion.V2,
            top=min(limit, 50),
            max_records=limit,
        )
        return tuple(
            map_production_order(
                row,
                source_type=SourceSystemType.SAP_SANDBOX,
                system_id=self._system_id,
                endpoint=f"{endpoint}/A_ProductionOrder_2",
            )
            for row in rows
        )

    async def get_bills_of_materials(self, *, limit: int = 50) -> tuple[BillOfMaterials, ...]:
        endpoint = "/sap/opu/odata/sap/API_BILL_OF_MATERIAL_SRV"
        rows = await self._client.fetch_collection(
            endpoint,
            "MaterialBOMItem",
            version=ODataVersion.V2,
            top=min(limit, 50),
            max_records=limit,
        )
        return tuple(
            map_bill_of_material(
                row,
                source_type=SourceSystemType.SAP_SANDBOX,
                system_id=self._system_id,
                endpoint=f"{endpoint}/MaterialBOMItem",
            )
            for row in rows
        )

    async def execute_action(
        self,
        action: BusinessAction,
        *,
        approval: ApprovalRequest | None = None,
        idempotency_key: str | None = None,
        dry_run: bool = True,
    ) -> dict[str, str]:
        """Reject write execution explicitly because SAP Sandbox is strictly read-only."""
        logger.warning(
            "sap_sandbox_write_blocked",
            action_id=action.id,
            action_type=action.action_type,
            dry_run=dry_run,
            has_approval=approval is not None,
            idempotency_key=idempotency_key,
        )
        raise ReadOnlyProviderError(
            "SAPSandboxProvider is strictly read-only; route execution to SyntheticERPProvider "
            "simulator or an authorized SAPLiveProvider."
        )

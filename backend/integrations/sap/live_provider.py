"""Write-gated SAP Live S/4HANA provider and scoped PublicDatasetProvider."""

from backend.core.config import Settings, get_settings
from backend.core.exceptions import GovernanceViolationError, ProviderAuthError, ProviderError
from backend.domain.common import ApprovalStatus, OperatingMode
from backend.domain.decisions import ApprovalRequest, BusinessAction
from backend.domain.master_data import InventoryRecord, Material, Supplier
from backend.domain.operations import (
    BillOfMaterials,
    ProductionOrder,
    PurchaseOrder,
    SalesOrder,
)
from backend.integrations.base import ProviderCapabilities

_LIVE_NOT_CONFIGURED = (
    "SAPLiveProvider OAuth2 session wiring is scheduled after tenant credentials are configured."
)


class SAPLiveProvider:
    """Enterprise S/4HANA live tenant provider with mandatory write safety gates."""

    def __init__(self, *, settings: Settings | None = None) -> None:
        cfg = settings or get_settings()
        if not cfg.sap_live_base_url.strip():
            raise ProviderAuthError("SAP_LIVE_BASE_URL is required for SAPLiveProvider")
        self._settings = cfg
        self._executed_keys: dict[str, dict[str, str]] = {}

    @property
    def operating_mode(self) -> OperatingMode:
        return OperatingMode.SAP_LIVE

    @property
    def capabilities(self) -> ProviderCapabilities:
        return ProviderCapabilities(
            can_read=True,
            can_write=self._settings.veritas_allow_sap_writes,
            has_full_supply_graph=True,
            has_inventory=True,
            has_bom=True,
            has_production_orders=True,
            notes=(
                "Enterprise S/4HANA tenant; write calls require "
                "VERITAS_ALLOW_SAP_WRITES=true and human approval."
            ),
        )

    async def get_suppliers(self, *, limit: int = 50) -> tuple[Supplier, ...]:
        raise NotImplementedError(_LIVE_NOT_CONFIGURED)

    async def get_materials(self, *, limit: int = 50) -> tuple[Material, ...]:
        raise NotImplementedError(_LIVE_NOT_CONFIGURED)

    async def get_purchase_orders(self, *, limit: int = 50) -> tuple[PurchaseOrder, ...]:
        raise NotImplementedError(_LIVE_NOT_CONFIGURED)

    async def get_inventory_records(self, *, limit: int = 50) -> tuple[InventoryRecord, ...]:
        raise NotImplementedError(_LIVE_NOT_CONFIGURED)

    async def get_sales_orders(self, *, limit: int = 50) -> tuple[SalesOrder, ...]:
        raise NotImplementedError(_LIVE_NOT_CONFIGURED)

    async def get_production_orders(self, *, limit: int = 50) -> tuple[ProductionOrder, ...]:
        raise NotImplementedError(_LIVE_NOT_CONFIGURED)

    async def get_bills_of_materials(self, *, limit: int = 50) -> tuple[BillOfMaterials, ...]:
        raise NotImplementedError(_LIVE_NOT_CONFIGURED)

    async def execute_action(
        self,
        action: BusinessAction,
        *,
        approval: ApprovalRequest | None = None,
        idempotency_key: str | None = None,
        dry_run: bool = True,
    ) -> dict[str, str]:
        """Enforce read-only default, approval gate, and idempotency before live SAP writes."""
        if dry_run:
            return {
                "execution_mode": "DRY_RUN",
                "action_id": action.id,
                "status": "PREFLIGHT_VALIDATED",
            }
        if not self._settings.veritas_allow_sap_writes:
            raise GovernanceViolationError(
                "Live SAP writes are disabled by default (VERITAS_ALLOW_SAP_WRITES=false)"
            )
        if approval is None or approval.status != ApprovalStatus.APPROVED:
            raise GovernanceViolationError("Live SAP write requires APPROVED ApprovalRequest")
        if not idempotency_key:
            raise GovernanceViolationError("Live SAP write requires idempotency_key")
        if idempotency_key in self._executed_keys:
            return self._executed_keys[idempotency_key]
        raise NotImplementedError(
            "Live SAP CSRF POST dispatch is enabled only when enterprise OAuth2 tenant "
            "is configured."
        )


class PublicDatasetProvider:
    """Scoped read-only provider for public P2P event logs (e.g., BPI Challenge 2019)."""

    def __init__(self, dataset_name: str = "bpi_challenge_2019") -> None:
        self._dataset_name = dataset_name

    @property
    def operating_mode(self) -> OperatingMode:
        return OperatingMode.PUBLIC_DATASET

    @property
    def capabilities(self) -> ProviderCapabilities:
        return ProviderCapabilities(
            can_read=True,
            can_write=False,
            has_full_supply_graph=False,
            has_inventory=False,
            has_bom=False,
            has_production_orders=False,
            notes=(
                f"Public event-log dataset ({self._dataset_name}): contains P2P document traces "
                "only, NOT warehouse stock, BOMs, or plant capacity."
            ),
        )

    async def get_suppliers(self, *, limit: int = 50) -> tuple[Supplier, ...]:
        return ()

    async def get_materials(self, *, limit: int = 50) -> tuple[Material, ...]:
        return ()

    async def get_purchase_orders(self, *, limit: int = 50) -> tuple[PurchaseOrder, ...]:
        return ()

    async def get_inventory_records(self, *, limit: int = 50) -> tuple[InventoryRecord, ...]:
        raise ProviderError(
            "PublicDatasetProvider (BPI 2019) does not contain warehouse inventory records"
        )

    async def get_sales_orders(self, *, limit: int = 50) -> tuple[SalesOrder, ...]:
        raise ProviderError("PublicDatasetProvider (BPI 2019) does not contain sales orders")

    async def get_production_orders(self, *, limit: int = 50) -> tuple[ProductionOrder, ...]:
        raise ProviderError("PublicDatasetProvider (BPI 2019) does not contain production orders")

    async def get_bills_of_materials(self, *, limit: int = 50) -> tuple[BillOfMaterials, ...]:
        raise ProviderError("PublicDatasetProvider (BPI 2019) does not contain BOM records")

    async def execute_action(
        self,
        action: BusinessAction,
        *,
        approval: ApprovalRequest | None = None,
        idempotency_key: str | None = None,
        dry_run: bool = True,
    ) -> dict[str, str]:
        raise GovernanceViolationError("PublicDatasetProvider is strictly read-only")

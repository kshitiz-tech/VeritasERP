"""Provider-independent ERP integration contract and capability descriptors."""

from typing import Protocol, runtime_checkable

from backend.domain.common import OperatingMode, VeritasModel
from backend.domain.decisions import ApprovalRequest, BusinessAction
from backend.domain.master_data import InventoryRecord, Material, Supplier
from backend.domain.operations import (
    BillOfMaterials,
    ProductionOrder,
    PurchaseOrder,
    SalesOrder,
)


class ProviderCapabilities(VeritasModel):
    """Explicit capability flags preventing silent substitution of missing ERP data."""

    can_read: bool = True
    can_write: bool = False
    has_full_supply_graph: bool = False
    has_inventory: bool = False
    has_bom: bool = False
    has_production_orders: bool = False
    notes: str = ""


@runtime_checkable
class ERPDataProvider(Protocol):
    """Provider-independent async interface exposing normalized VeritasERP domain objects."""

    @property
    def operating_mode(self) -> OperatingMode:
        """Return explicit operating mode for provenance and UI banners."""
        ...

    @property
    def capabilities(self) -> ProviderCapabilities:
        """Declare which domain entities and write operations this provider supports."""
        ...

    async def get_suppliers(self, *, limit: int = 50) -> tuple[Supplier, ...]:
        """Fetch normalized suppliers."""
        ...

    async def get_materials(self, *, limit: int = 50) -> tuple[Material, ...]:
        """Fetch normalized materials/products."""
        ...

    async def get_purchase_orders(self, *, limit: int = 50) -> tuple[PurchaseOrder, ...]:
        """Fetch normalized purchase orders with line items."""
        ...

    async def get_inventory_records(self, *, limit: int = 50) -> tuple[InventoryRecord, ...]:
        """Fetch normalized inventory stock records."""
        ...

    async def get_sales_orders(self, *, limit: int = 50) -> tuple[SalesOrder, ...]:
        """Fetch normalized sales orders."""
        ...

    async def get_production_orders(self, *, limit: int = 50) -> tuple[ProductionOrder, ...]:
        """Fetch normalized production orders."""
        ...

    async def get_bills_of_materials(self, *, limit: int = 50) -> tuple[BillOfMaterials, ...]:
        """Fetch normalized bill-of-material components."""
        ...

    async def execute_action(
        self,
        action: BusinessAction,
        *,
        approval: ApprovalRequest | None = None,
        idempotency_key: str | None = None,
        dry_run: bool = True,
    ) -> dict[str, str]:
        """Execute or simulate an approved business action."""
        ...

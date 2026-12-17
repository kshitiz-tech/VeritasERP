"""Synthetic Digital Twin ERPDataProvider exposing ONLY ObservableERPState."""

from backend.core.exceptions import GovernanceViolationError
from backend.core.logging import get_logger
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
from backend.simulation.digital_twin import ObservableERPState

logger = get_logger(__name__)


class SyntheticERPProvider:
    """ERPDataProvider backed strictly by ObservableERPState (no latent ground-truth leakage)."""

    def __init__(self, observable_state: ObservableERPState) -> None:
        self._state = observable_state
        self._executed_keys: dict[str, dict[str, str]] = {}

    @property
    def operating_mode(self) -> OperatingMode:
        return OperatingMode.SYNTHETIC_TWIN

    @property
    def capabilities(self) -> ProviderCapabilities:
        return ProviderCapabilities(
            can_read=True,
            can_write=True,
            has_full_supply_graph=True,
            has_inventory=True,
            has_bom=True,
            has_production_orders=True,
            notes=(
                f"Seeded synthetic digital twin ({self._state.config_version}, "
                f"seed={self._state.seed}). Writes execute inside simulator only."
            ),
        )

    async def get_suppliers(self, *, limit: int = 50) -> tuple[Supplier, ...]:
        return self._state.suppliers[:limit]

    async def get_materials(self, *, limit: int = 50) -> tuple[Material, ...]:
        return self._state.materials[:limit]

    async def get_purchase_orders(self, *, limit: int = 50) -> tuple[PurchaseOrder, ...]:
        return self._state.purchase_orders[:limit]

    async def get_inventory_records(self, *, limit: int = 50) -> tuple[InventoryRecord, ...]:
        return self._state.inventory_records[:limit]

    async def get_sales_orders(self, *, limit: int = 50) -> tuple[SalesOrder, ...]:
        return self._state.sales_orders[:limit]

    async def get_production_orders(self, *, limit: int = 50) -> tuple[ProductionOrder, ...]:
        return self._state.production_orders[:limit]

    async def get_bills_of_materials(self, *, limit: int = 50) -> tuple[BillOfMaterials, ...]:
        return self._state.bills_of_materials[:limit]

    async def execute_action(
        self,
        action: BusinessAction,
        *,
        approval: ApprovalRequest | None = None,
        idempotency_key: str | None = None,
        dry_run: bool = True,
    ) -> dict[str, str]:
        """Simulate execution after verifying approval and idempotency invariants."""
        if not dry_run:
            if approval is None or approval.status != ApprovalStatus.APPROVED:
                raise GovernanceViolationError(
                    "Non-dry-run action execution requires an APPROVED ApprovalRequest"
                )
            if not idempotency_key:
                raise GovernanceViolationError(
                    "Non-dry-run action execution requires idempotency_key"
                )
            if idempotency_key in self._executed_keys:
                return self._executed_keys[idempotency_key]

        result = {
            "execution_mode": "DRY_RUN" if dry_run else "SIMULATED",
            "action_id": action.id,
            "action_type": action.action_type,
            "config_version": self._state.config_version,
            "seed": str(self._state.seed),
            "status": "SIMULATED_SUCCESS",
        }
        if not dry_run and idempotency_key:
            self._executed_keys[idempotency_key] = result
        logger.info("synthetic_action_executed", **result)
        return result

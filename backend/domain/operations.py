"""Transactional and structural operational entities."""

from datetime import datetime

from pydantic import Field, model_validator

from backend.domain.common import (
    MoneyAmount,
    QuantityWithUnit,
    SourceProvenance,
    UncertaintyMetadata,
    VeritasModel,
)


class PurchaseOrderItem(VeritasModel):
    """Line item within a PurchaseOrder."""

    po_id: str = Field(min_length=1, max_length=64)
    item_number: str = Field(min_length=1, max_length=16)
    material_id: str = Field(min_length=1, max_length=64)
    quantity: QuantityWithUnit
    unit_price: MoneyAmount
    expected_delivery_date: datetime
    confirmed_delivery_date: datetime | None = None
    status: str = Field(default="OPEN", min_length=1, max_length=32)
    provenance: SourceProvenance
    uncertainty: UncertaintyMetadata = Field(default_factory=UncertaintyMetadata)

    @model_validator(mode="after")
    def validate_item(self) -> "PurchaseOrderItem":
        """Ensure positive quantity and non-negative unit price."""
        if self.quantity.value <= 0.0:
            raise ValueError("PurchaseOrderItem quantity must be > 0")
        if self.unit_price.amount < 0.0:
            raise ValueError("PurchaseOrderItem unit_price must be >= 0")
        return self


class PurchaseOrder(VeritasModel):
    """Procurement order placed with a supplier."""

    id: str = Field(min_length=1, max_length=64)
    supplier_id: str = Field(min_length=1, max_length=64)
    order_date: datetime
    currency: str = Field(default="USD", min_length=3, max_length=3)
    status: str = Field(default="OPEN", min_length=1, max_length=32)
    items: tuple[PurchaseOrderItem, ...] = Field(min_length=1)
    payment_terms_days: int = Field(default=30, ge=0)
    provenance: SourceProvenance

    @model_validator(mode="after")
    def validate_order(self) -> "PurchaseOrder":
        """Verify line items reference this PO ID and match currency."""
        normalized_currency = self.currency.strip().upper()
        for item in self.items:
            if item.po_id != self.id:
                raise ValueError(f"Item po_id {item.po_id!r} does not match PO {self.id!r}")
            if item.unit_price.currency != normalized_currency:
                raise ValueError("All PurchaseOrderItem currencies must match PO currency")
        return self

    @property
    def total_amount(self) -> float:
        """Deterministic sum of line item values."""
        return sum(item.quantity.value * item.unit_price.amount for item in self.items)


class BillOfMaterials(VeritasModel):
    """Component requirement linking a finished/parent material to a component material."""

    id: str = Field(min_length=1, max_length=64)
    finished_material_id: str = Field(min_length=1, max_length=64)
    component_material_id: str = Field(min_length=1, max_length=64)
    quantity_per_unit: float = Field(gt=0.0)
    unit: str = Field(min_length=1, max_length=16)
    alternative_group: str | None = Field(default=None, max_length=32)
    provenance: SourceProvenance

    @model_validator(mode="after")
    def validate_non_self_bom(self) -> "BillOfMaterials":
        """Reject trivial self-loop BOM edges."""
        if self.finished_material_id == self.component_material_id:
            raise ValueError("finished_material_id cannot equal component_material_id")
        return self


class ProductionOrder(VeritasModel):
    """Scheduled manufacturing order on a production facility."""

    id: str = Field(min_length=1, max_length=64)
    facility_id: str = Field(min_length=1, max_length=64)
    material_id: str = Field(min_length=1, max_length=64)
    target_quantity: QuantityWithUnit
    scheduled_start: datetime
    due_date: datetime
    priority: int = Field(default=1, ge=1, le=10)
    status: str = Field(default="RELEASED", min_length=1, max_length=32)
    provenance: SourceProvenance
    uncertainty: UncertaintyMetadata = Field(default_factory=UncertaintyMetadata)

    @model_validator(mode="after")
    def validate_dates_and_qty(self) -> "ProductionOrder":
        """Ensure positive target quantity and valid schedule window."""
        if self.target_quantity.value <= 0.0:
            raise ValueError("ProductionOrder target_quantity must be > 0")
        if self.scheduled_start > self.due_date:
            raise ValueError("ProductionOrder scheduled_start must be <= due_date")
        return self


class SalesOrder(VeritasModel):
    """Customer demand obligation with SLA deadline and late-delivery penalties."""

    id: str = Field(min_length=1, max_length=64)
    customer_id: str = Field(min_length=1, max_length=64)
    material_id: str = Field(min_length=1, max_length=64)
    ordered_quantity: QuantityWithUnit
    unit_revenue: MoneyAmount
    due_date: datetime
    late_penalty_per_day: MoneyAmount
    max_tolerable_delay_days: float = Field(ge=0.0)
    priority: int = Field(default=1, ge=1, le=10)
    status: str = Field(default="OPEN", min_length=1, max_length=32)
    provenance: SourceProvenance

    @model_validator(mode="after")
    def validate_sales_order(self) -> "SalesOrder":
        """Ensure positive quantity and non-negative monetary terms."""
        if self.ordered_quantity.value <= 0.0:
            raise ValueError("SalesOrder ordered_quantity must be > 0")
        if self.unit_revenue.amount < 0.0 or self.late_penalty_per_day.amount < 0.0:
            raise ValueError("unit_revenue and late_penalty_per_day must be >= 0")
        return self


class Shipment(VeritasModel):
    """Inbound or inter-warehouse logistics movement."""

    id: str = Field(min_length=1, max_length=64)
    reference_order_id: str = Field(min_length=1, max_length=64)
    origin_id: str = Field(min_length=1, max_length=64)
    destination_id: str = Field(min_length=1, max_length=64)
    material_id: str = Field(min_length=1, max_length=64)
    quantity: QuantityWithUnit
    transport_cost: MoneyAmount
    departure_at: datetime
    estimated_arrival_at: datetime
    actual_arrival_at: datetime | None = None
    status: str = Field(default="IN_TRANSIT", min_length=1, max_length=32)
    provenance: SourceProvenance
    uncertainty: UncertaintyMetadata = Field(default_factory=UncertaintyMetadata)

    @model_validator(mode="after")
    def validate_shipment(self) -> "Shipment":
        """Verify positive quantity, non-negative cost, and arrival ordering."""
        if self.quantity.value <= 0.0:
            raise ValueError("Shipment quantity must be > 0")
        if self.transport_cost.amount < 0.0:
            raise ValueError("Shipment transport_cost must be >= 0")
        if self.departure_at > self.estimated_arrival_at:
            raise ValueError("departure_at must be <= estimated_arrival_at")
        return self

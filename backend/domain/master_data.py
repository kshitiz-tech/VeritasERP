"""Master-data domain entities: Supplier, Material, Warehouse, Inventory, Customer, Facility."""

from datetime import datetime

from pydantic import Field, model_validator

from backend.domain.common import (
    MoneyAmount,
    QuantityWithUnit,
    SourceProvenance,
    UncertaintyMetadata,
    VeritasModel,
    utc_now,
)


class Supplier(VeritasModel):
    """External vendor supplying materials with capacity, MOQ, and lead-time uncertainty."""

    id: str = Field(min_length=1, max_length=64)
    name: str = Field(min_length=1, max_length=200)
    country: str = Field(min_length=2, max_length=64)
    reliability_score: float = Field(gt=0.0, le=1.0)
    base_lead_time_days: float = Field(ge=0.0)
    lead_time_std_days: float = Field(default=0.0, ge=0.0)
    switching_cost: MoneyAmount
    min_order_quantity: float = Field(default=0.0, ge=0.0)
    max_capacity_units: float = Field(gt=0.0)
    is_eligible: bool = True
    provenance: SourceProvenance
    uncertainty: UncertaintyMetadata = Field(default_factory=UncertaintyMetadata)

    @model_validator(mode="after")
    def validate_capacity_vs_moq(self) -> "Supplier":
        """Ensure maximum supplier capacity meets or exceeds MOQ."""
        if self.switching_cost.amount < 0.0:
            raise ValueError("switching_cost must be non-negative")
        if self.max_capacity_units < self.min_order_quantity:
            raise ValueError("max_capacity_units must be >= min_order_quantity")
        return self


class Material(VeritasModel):
    """Raw component, subassembly, or finished good identified in ERP master data."""

    id: str = Field(min_length=1, max_length=64)
    sku: str = Field(min_length=1, max_length=64)
    name: str = Field(min_length=1, max_length=200)
    base_unit: str = Field(min_length=1, max_length=16)
    standard_unit_cost: MoneyAmount
    substitute_material_ids: tuple[str, ...] = ()
    is_critical: bool = False
    provenance: SourceProvenance

    @model_validator(mode="after")
    def validate_material(self) -> "Material":
        """Reject negative standard cost and self-substitution."""
        if self.standard_unit_cost.amount < 0.0:
            raise ValueError("standard_unit_cost must be non-negative")
        if self.id in self.substitute_material_ids:
            raise ValueError("Material cannot list itself as a substitute")
        return self


class Warehouse(VeritasModel):
    """Storage facility with physical capacity and holding cost parameters."""

    id: str = Field(min_length=1, max_length=64)
    name: str = Field(min_length=1, max_length=200)
    location: str = Field(min_length=1, max_length=128)
    capacity_units: float = Field(gt=0.0)
    holding_cost_per_unit_day: MoneyAmount
    provenance: SourceProvenance

    @model_validator(mode="after")
    def validate_holding_cost(self) -> "Warehouse":
        """Reject negative holding costs."""
        if self.holding_cost_per_unit_day.amount < 0.0:
            raise ValueError("holding_cost_per_unit_day must be non-negative")
        return self


class InventoryRecord(VeritasModel):
    """Observed material stock at a warehouse with explicit measurement uncertainty."""

    id: str = Field(min_length=1, max_length=64)
    material_id: str = Field(min_length=1, max_length=64)
    warehouse_id: str = Field(min_length=1, max_length=64)
    quantity_on_hand: QuantityWithUnit
    reserved_quantity: QuantityWithUnit
    stock_type: str = Field(default="UNRESTRICTED", min_length=1, max_length=32)
    observed_at: datetime = Field(default_factory=utc_now)
    provenance: SourceProvenance
    uncertainty: UncertaintyMetadata = Field(default_factory=UncertaintyMetadata)

    @model_validator(mode="after")
    def validate_quantities(self) -> "InventoryRecord":
        """Ensure unit consistency and reserved_quantity <= quantity_on_hand."""
        if self.quantity_on_hand.unit != self.reserved_quantity.unit:
            raise ValueError("quantity_on_hand and reserved_quantity units must match")
        if self.reserved_quantity.value > self.quantity_on_hand.value:
            raise ValueError("reserved_quantity cannot exceed quantity_on_hand")
        return self

    @property
    def unrestricted_available(self) -> float:
        """Available unreserved stock quantity."""
        return self.quantity_on_hand.value - self.reserved_quantity.value


class Customer(VeritasModel):
    """Downstream customer entity associated with sales orders and SLA terms."""

    id: str = Field(min_length=1, max_length=64)
    name: str = Field(min_length=1, max_length=200)
    tier: str = Field(default="STANDARD", min_length=1, max_length=32)
    sla_penalty_multiplier: float = Field(default=1.0, ge=0.0)
    provenance: SourceProvenance


class ProductionFacility(VeritasModel):
    """Manufacturing plant/line converting components into finished goods."""

    id: str = Field(min_length=1, max_length=64)
    name: str = Field(min_length=1, max_length=200)
    daily_capacity_units: float = Field(gt=0.0)
    changeover_cost: MoneyAmount
    status: str = Field(default="OPERATIONAL", min_length=1, max_length=32)
    provenance: SourceProvenance
    uncertainty: UncertaintyMetadata = Field(default_factory=UncertaintyMetadata)

    @model_validator(mode="after")
    def validate_cost(self) -> "ProductionFacility":
        """Reject negative changeover cost."""
        if self.changeover_cost.amount < 0.0:
            raise ValueError("changeover_cost must be non-negative")
        return self

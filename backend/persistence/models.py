"""SQLAlchemy 2.0 ORM tables for VeritasERP transactional and audit records."""

from datetime import datetime
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from backend.persistence.base import Base

JsonType = JSON().with_variant(JSONB(), "postgresql")


class SupplierORM(Base):
    __tablename__ = "suppliers"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    country: Mapped[str] = mapped_column(String(64), nullable=False)
    reliability_score: Mapped[float] = mapped_column(Float, nullable=False)
    base_lead_time_days: Mapped[float] = mapped_column(Float, nullable=False)
    lead_time_std_days: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    switching_cost_amount: Mapped[float] = mapped_column(Float, nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="USD")
    min_order_quantity: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    max_capacity_units: Mapped[float] = mapped_column(Float, nullable=False)
    is_eligible: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    provenance: Mapped[dict[str, Any]] = mapped_column(JsonType, nullable=False)
    uncertainty: Mapped[dict[str, Any]] = mapped_column(JsonType, nullable=False)


class MaterialORM(Base):
    __tablename__ = "materials"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    sku: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    base_unit: Mapped[str] = mapped_column(String(16), nullable=False)
    standard_unit_cost: Mapped[float] = mapped_column(Float, nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="USD")
    substitute_material_ids: Mapped[list[str]] = mapped_column(JsonType, nullable=False)
    is_critical: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    provenance: Mapped[dict[str, Any]] = mapped_column(JsonType, nullable=False)


class WarehouseORM(Base):
    __tablename__ = "warehouses"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    location: Mapped[str] = mapped_column(String(128), nullable=False)
    capacity_units: Mapped[float] = mapped_column(Float, nullable=False)
    holding_cost_per_unit_day: Mapped[float] = mapped_column(Float, nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="USD")
    provenance: Mapped[dict[str, Any]] = mapped_column(JsonType, nullable=False)


class InventoryRecordORM(Base):
    __tablename__ = "inventory_records"
    __table_args__ = (
        UniqueConstraint("material_id", "warehouse_id", "stock_type", name="uq_inv_mat_wh_type"),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    material_id: Mapped[str] = mapped_column(ForeignKey("materials.id"), nullable=False)
    warehouse_id: Mapped[str] = mapped_column(ForeignKey("warehouses.id"), nullable=False)
    quantity_on_hand: Mapped[float] = mapped_column(Float, nullable=False)
    reserved_quantity: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    unit: Mapped[str] = mapped_column(String(16), nullable=False)
    stock_type: Mapped[str] = mapped_column(String(32), nullable=False, default="UNRESTRICTED")
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    provenance: Mapped[dict[str, Any]] = mapped_column(JsonType, nullable=False)
    uncertainty: Mapped[dict[str, Any]] = mapped_column(JsonType, nullable=False)


class CustomerORM(Base):
    __tablename__ = "customers"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    tier: Mapped[str] = mapped_column(String(32), nullable=False, default="STANDARD")
    sla_penalty_multiplier: Mapped[float] = mapped_column(Float, nullable=False, default=1.0)
    provenance: Mapped[dict[str, Any]] = mapped_column(JsonType, nullable=False)


class ProductionFacilityORM(Base):
    __tablename__ = "production_facilities"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    daily_capacity_units: Mapped[float] = mapped_column(Float, nullable=False)
    changeover_cost: Mapped[float] = mapped_column(Float, nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="USD")
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="OPERATIONAL")
    provenance: Mapped[dict[str, Any]] = mapped_column(JsonType, nullable=False)
    uncertainty: Mapped[dict[str, Any]] = mapped_column(JsonType, nullable=False)


class PurchaseOrderORM(Base):
    __tablename__ = "purchase_orders"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    supplier_id: Mapped[str] = mapped_column(ForeignKey("suppliers.id"), nullable=False)
    order_date: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="USD")
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    payment_terms_days: Mapped[int] = mapped_column(Integer, nullable=False, default=30)
    provenance: Mapped[dict[str, Any]] = mapped_column(JsonType, nullable=False)


class PurchaseOrderItemORM(Base):
    __tablename__ = "purchase_order_items"
    __table_args__ = (UniqueConstraint("po_id", "item_number", name="uq_po_item_number"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    po_id: Mapped[str] = mapped_column(ForeignKey("purchase_orders.id"), nullable=False)
    item_number: Mapped[str] = mapped_column(String(16), nullable=False)
    material_id: Mapped[str] = mapped_column(ForeignKey("materials.id"), nullable=False)
    quantity: Mapped[float] = mapped_column(Float, nullable=False)
    unit: Mapped[str] = mapped_column(String(16), nullable=False)
    unit_price: Mapped[float] = mapped_column(Float, nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="USD")
    expected_delivery_date: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    confirmed_delivery_date: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    provenance: Mapped[dict[str, Any]] = mapped_column(JsonType, nullable=False)
    uncertainty: Mapped[dict[str, Any]] = mapped_column(JsonType, nullable=False)


class BillOfMaterialsORM(Base):
    __tablename__ = "bills_of_materials"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    finished_material_id: Mapped[str] = mapped_column(ForeignKey("materials.id"), nullable=False)
    component_material_id: Mapped[str] = mapped_column(ForeignKey("materials.id"), nullable=False)
    quantity_per_unit: Mapped[float] = mapped_column(Float, nullable=False)
    unit: Mapped[str] = mapped_column(String(16), nullable=False)
    alternative_group: Mapped[str | None] = mapped_column(String(32), nullable=True)
    provenance: Mapped[dict[str, Any]] = mapped_column(JsonType, nullable=False)


class ProductionOrderORM(Base):
    __tablename__ = "production_orders"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    facility_id: Mapped[str] = mapped_column(ForeignKey("production_facilities.id"), nullable=False)
    material_id: Mapped[str] = mapped_column(ForeignKey("materials.id"), nullable=False)
    target_quantity: Mapped[float] = mapped_column(Float, nullable=False)
    unit: Mapped[str] = mapped_column(String(16), nullable=False)
    scheduled_start: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    due_date: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    priority: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    provenance: Mapped[dict[str, Any]] = mapped_column(JsonType, nullable=False)
    uncertainty: Mapped[dict[str, Any]] = mapped_column(JsonType, nullable=False)


class SalesOrderORM(Base):
    __tablename__ = "sales_orders"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    customer_id: Mapped[str] = mapped_column(ForeignKey("customers.id"), nullable=False)
    material_id: Mapped[str] = mapped_column(ForeignKey("materials.id"), nullable=False)
    ordered_quantity: Mapped[float] = mapped_column(Float, nullable=False)
    unit: Mapped[str] = mapped_column(String(16), nullable=False)
    unit_revenue: Mapped[float] = mapped_column(Float, nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="USD")
    due_date: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    late_penalty_per_day: Mapped[float] = mapped_column(Float, nullable=False)
    max_tolerable_delay_days: Mapped[float] = mapped_column(Float, nullable=False)
    priority: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    provenance: Mapped[dict[str, Any]] = mapped_column(JsonType, nullable=False)


class ShipmentORM(Base):
    __tablename__ = "shipments"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    reference_order_id: Mapped[str] = mapped_column(String(64), nullable=False)
    origin_id: Mapped[str] = mapped_column(String(64), nullable=False)
    destination_id: Mapped[str] = mapped_column(String(64), nullable=False)
    material_id: Mapped[str] = mapped_column(ForeignKey("materials.id"), nullable=False)
    quantity: Mapped[float] = mapped_column(Float, nullable=False)
    unit: Mapped[str] = mapped_column(String(16), nullable=False)
    transport_cost: Mapped[float] = mapped_column(Float, nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="USD")
    departure_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    estimated_arrival_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    actual_arrival_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    provenance: Mapped[dict[str, Any]] = mapped_column(JsonType, nullable=False)
    uncertainty: Mapped[dict[str, Any]] = mapped_column(JsonType, nullable=False)


class DisruptionEventORM(Base):
    __tablename__ = "disruption_events"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    disruption_type: Mapped[str] = mapped_column(String(64), nullable=False)
    severity: Mapped[float] = mapped_column(Float, nullable=False)
    affected_entity_type: Mapped[str] = mapped_column(String(64), nullable=False)
    affected_entity_id: Mapped[str] = mapped_column(String(64), nullable=False)
    estimated_delay_days: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    capacity_reduction_fraction: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    reported_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    is_untrusted_text: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    provenance: Mapped[dict[str, Any]] = mapped_column(JsonType, nullable=False)
    uncertainty: Mapped[dict[str, Any]] = mapped_column(JsonType, nullable=False)


class DecisionORM(Base):
    __tablename__ = "decisions"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    disruption_id: Mapped[str] = mapped_column(ForeignKey("disruption_events.id"), nullable=False)
    operating_mode: Mapped[str] = mapped_column(String(32), nullable=False)
    selected_action_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    candidate_actions: Mapped[list[dict[str, Any]]] = mapped_column(JsonType, nullable=False)
    optimal_cost_amount: Mapped[float | None] = mapped_column(Float, nullable=True)
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="USD")
    optimality_status: Mapped[str] = mapped_column(String(64), nullable=False)
    verification_verdict: Mapped[str] = mapped_column(String(64), nullable=False)
    robustness_certificate: Mapped[dict[str, Any] | None] = mapped_column(JsonType, nullable=True)
    explanation_trace_ids: Mapped[list[str]] = mapped_column(JsonType, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    provenance: Mapped[dict[str, Any]] = mapped_column(JsonType, nullable=False)


class ApprovalRequestORM(Base):
    __tablename__ = "approval_requests"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    decision_id: Mapped[str] = mapped_column(ForeignKey("decisions.id"), nullable=False)
    required_role: Mapped[str] = mapped_column(String(64), nullable=False)
    requested_by: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    rationale: Mapped[str] = mapped_column(Text, nullable=False)
    financial_exposure: Mapped[float] = mapped_column(Float, nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="USD")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    decided_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    decision_note: Mapped[str | None] = mapped_column(Text, nullable=True)


class AuditEventORM(Base):
    __tablename__ = "audit_events"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    sequence_number: Mapped[int] = mapped_column(Integer, nullable=False, unique=True)
    event_type: Mapped[str] = mapped_column(String(64), nullable=False)
    actor: Mapped[str] = mapped_column(String(64), nullable=False)
    operating_mode: Mapped[str] = mapped_column(String(32), nullable=False)
    entity_type: Mapped[str] = mapped_column(String(64), nullable=False)
    entity_id: Mapped[str] = mapped_column(String(64), nullable=False)
    payload: Mapped[dict[str, Any]] = mapped_column(JsonType, nullable=False)
    payload_hash: Mapped[str] = mapped_column(String(128), nullable=False)
    prev_hash: Mapped[str] = mapped_column(String(128), nullable=False)
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

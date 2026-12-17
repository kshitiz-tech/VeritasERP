"""Typed node, edge, and query result schemas for the Enterprise Knowledge Graph."""

from datetime import datetime
from enum import StrEnum

from pydantic import Field

from backend.domain.common import VeritasModel


class NodeType(StrEnum):
    """Heterogeneous node types in the enterprise dependency graph."""

    SUPPLIER = "Supplier"
    MATERIAL = "Material"
    WAREHOUSE = "Warehouse"
    PURCHASE_ORDER = "PurchaseOrder"
    PRODUCTION_FACILITY = "ProductionFacility"
    PRODUCTION_ORDER = "ProductionOrder"
    SALES_ORDER = "SalesOrder"
    CUSTOMER = "Customer"


class EdgeType(StrEnum):
    """Directed relationship types in the enterprise dependency graph."""

    SUPPLIES = "SUPPLIES"
    CONTAINS = "CONTAINS"
    REQUIRES = "REQUIRES"
    STORED_AT = "STORED_AT"
    PRODUCES = "PRODUCES"
    FULFILLS = "FULFILLS"
    DEPENDS_ON = "DEPENDS_ON"
    DELIVERS_TO = "DELIVERS_TO"


def make_node_id(node_type: NodeType, entity_id: str) -> str:
    """Construct a collision-free namespaced node identifier."""
    return f"{node_type.value}:{entity_id}"


class ImpactedNode(VeritasModel):
    """Downstream node reached during disruption propagation."""

    node_id: str
    entity_id: str
    node_type: NodeType
    hop_distance: int = Field(ge=0)
    causal_path: tuple[str, ...]
    propagated_delay_days: float = Field(ge=0.0)
    slack_days: float | None = None
    earliest_impact_time: datetime | None = None
    importance_score: float = Field(ge=0.0, le=1.0)
    is_on_critical_path: bool = False


class CycleDetectionResult(VeritasModel):
    """Cycle check diagnostics across BOM and causal impact graphs."""

    has_cycles: bool
    bom_cycles: tuple[tuple[str, ...], ...] = ()
    impact_cycles: tuple[tuple[str, ...], ...] = ()


class AlternativeSupplierOption(VeritasModel):
    """Eligible alternative supplier capable of supplying a material."""

    supplier_id: str
    supplier_name: str
    material_id: str
    lead_time_days: float = Field(ge=0.0)
    lead_time_std_days: float = Field(ge=0.0)
    reliability_score: float = Field(gt=0.0, le=1.0)
    switching_cost: float = Field(ge=0.0)
    min_order_quantity: float = Field(ge=0.0)
    max_capacity_units: float = Field(gt=0.0)
    has_active_po: bool = False


class SubstituteInventoryOption(VeritasModel):
    """Available inventory at a warehouse (direct material or approved substitute)."""

    material_id: str
    is_substitute_material: bool
    warehouse_id: str
    warehouse_name: str
    unrestricted_available: float = Field(ge=0.0)
    holding_cost_per_unit_day: float = Field(ge=0.0)
    completeness_score: float = Field(ge=0.0, le=1.0)


class DisruptionPropagationResult(VeritasModel):
    """Complete deterministic downstream dependency and critical-path analysis."""

    disruption_id: str
    source_node_id: str
    impacted_nodes: tuple[ImpactedNode, ...]
    affected_materials: tuple[str, ...]
    affected_purchase_orders: tuple[str, ...]
    affected_production_orders: tuple[str, ...]
    affected_sales_orders: tuple[str, ...]
    affected_customers: tuple[str, ...]
    critical_path_node_ids: tuple[str, ...]
    max_propagated_delay_days: float = Field(ge=0.0)
    total_revenue_at_risk: float = Field(ge=0.0)
    max_daily_penalty_exposure: float = Field(ge=0.0)
    cycles_detected: tuple[tuple[str, ...], ...] = ()
    subgraph_nodes: tuple[str, ...] = ()
    subgraph_edges: tuple[tuple[str, str, str], ...] = ()

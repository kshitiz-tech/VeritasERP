"""NetworkX heterogeneous Enterprise Knowledge Graph builder."""

from collections.abc import Sequence
from datetime import datetime
from typing import Any

import networkx as nx

from backend.domain.master_data import (
    Customer,
    InventoryRecord,
    Material,
    ProductionFacility,
    Supplier,
    Warehouse,
)
from backend.domain.operations import (
    BillOfMaterials,
    ProductionOrder,
    PurchaseOrder,
    SalesOrder,
)
from backend.graph.schema import EdgeType, NodeType, make_node_id
from backend.simulation.digital_twin import ObservableERPState


class EnterpriseKnowledgeGraph:
    """Directed, heterogeneous supply-chain dependency graph backed by NetworkX."""

    def __init__(self) -> None:
        self.graph: nx.MultiDiGraph = nx.MultiDiGraph()
        self._entity_index: dict[str, dict[str, Any]] = {}

    @classmethod
    def from_observable_state(
        cls,
        state: ObservableERPState,
        *,
        additional_supply_links: Sequence[tuple[str, str]] = (),
    ) -> "EnterpriseKnowledgeGraph":
        """Build knowledge graph strictly from ObservableERPState (no latent leakage)."""
        return cls.from_entities(
            suppliers=state.suppliers,
            materials=state.materials,
            warehouses=state.warehouses,
            inventory_records=state.inventory_records,
            bills_of_materials=state.bills_of_materials,
            production_facilities=state.production_facilities,
            production_orders=state.production_orders,
            purchase_orders=state.purchase_orders,
            customers=state.customers,
            sales_orders=state.sales_orders,
            additional_supply_links=additional_supply_links,
        )

    @classmethod
    def from_entities(
        cls,
        *,
        suppliers: Sequence[Supplier] = (),
        materials: Sequence[Material] = (),
        warehouses: Sequence[Warehouse] = (),
        inventory_records: Sequence[InventoryRecord] = (),
        bills_of_materials: Sequence[BillOfMaterials] = (),
        production_facilities: Sequence[ProductionFacility] = (),
        production_orders: Sequence[ProductionOrder] = (),
        purchase_orders: Sequence[PurchaseOrder] = (),
        customers: Sequence[Customer] = (),
        sales_orders: Sequence[SalesOrder] = (),
        additional_supply_links: Sequence[tuple[str, str]] = (),
    ) -> "EnterpriseKnowledgeGraph":
        """Construct graph deterministically from normalized domain entities."""
        ekg = cls()
        ekg._add_master_nodes(
            suppliers=suppliers,
            materials=materials,
            warehouses=warehouses,
            production_facilities=production_facilities,
            customers=customers,
        )
        ekg._add_inventory_edges(inventory_records)
        ekg._add_bom_edges(bills_of_materials)
        ekg._add_purchase_order_edges(purchase_orders, additional_supply_links)
        ekg._add_production_and_sales_edges(
            production_orders=production_orders,
            sales_orders=sales_orders,
            bills_of_materials=bills_of_materials,
        )
        return ekg

    def _add_node(
        self,
        node_type: NodeType,
        entity_id: str,
        *,
        attributes: dict[str, Any],
    ) -> str:
        node_id = make_node_id(node_type, entity_id)
        payload = {"node_type": node_type, "entity_id": entity_id, **attributes}
        self.graph.add_node(node_id, **payload)
        self._entity_index[node_id] = payload
        return node_id

    def _add_master_nodes(
        self,
        *,
        suppliers: Sequence[Supplier],
        materials: Sequence[Material],
        warehouses: Sequence[Warehouse],
        production_facilities: Sequence[ProductionFacility],
        customers: Sequence[Customer],
    ) -> None:
        for sup in suppliers:
            self._add_node(
                NodeType.SUPPLIER,
                sup.id,
                attributes={
                    "name": sup.name,
                    "country": sup.country,
                    "reliability_score": sup.reliability_score,
                    "base_lead_time_days": sup.base_lead_time_days,
                    "lead_time_std_days": sup.lead_time_std_days,
                    "switching_cost": sup.switching_cost.amount,
                    "min_order_quantity": sup.min_order_quantity,
                    "max_capacity_units": sup.max_capacity_units,
                    "is_eligible": sup.is_eligible,
                },
            )
        for mat in materials:
            self._add_node(
                NodeType.MATERIAL,
                mat.id,
                attributes={
                    "sku": mat.sku,
                    "name": mat.name,
                    "base_unit": mat.base_unit,
                    "standard_unit_cost": mat.standard_unit_cost.amount,
                    "substitute_material_ids": mat.substitute_material_ids,
                    "is_critical": mat.is_critical,
                },
            )
        for wh in warehouses:
            self._add_node(
                NodeType.WAREHOUSE,
                wh.id,
                attributes={
                    "name": wh.name,
                    "location": wh.location,
                    "capacity_units": wh.capacity_units,
                    "holding_cost_per_unit_day": wh.holding_cost_per_unit_day.amount,
                },
            )
        for fac in production_facilities:
            self._add_node(
                NodeType.PRODUCTION_FACILITY,
                fac.id,
                attributes={
                    "name": fac.name,
                    "daily_capacity_units": fac.daily_capacity_units,
                    "changeover_cost": fac.changeover_cost.amount,
                    "status": fac.status,
                },
            )
        for cust in customers:
            self._add_node(
                NodeType.CUSTOMER,
                cust.id,
                attributes={
                    "name": cust.name,
                    "tier": cust.tier,
                    "sla_penalty_multiplier": cust.sla_penalty_multiplier,
                },
            )

    def _add_inventory_edges(self, inventory_records: Sequence[InventoryRecord]) -> None:
        for inv in inventory_records:
            mat_node = make_node_id(NodeType.MATERIAL, inv.material_id)
            wh_node = make_node_id(NodeType.WAREHOUSE, inv.warehouse_id)
            if mat_node in self.graph and wh_node in self.graph:
                self.graph.add_edge(
                    mat_node,
                    wh_node,
                    key=f"{EdgeType.STORED_AT.value}:{inv.id}",
                    edge_type=EdgeType.STORED_AT,
                    record_id=inv.id,
                    unrestricted_available=inv.unrestricted_available,
                    quantity_on_hand=inv.quantity_on_hand.value,
                    reserved_quantity=inv.reserved_quantity.value,
                    stock_type=inv.stock_type,
                    completeness_score=inv.uncertainty.completeness_score,
                )

    def _add_bom_edges(self, bills_of_materials: Sequence[BillOfMaterials]) -> None:
        for bom in bills_of_materials:
            fg_node = make_node_id(NodeType.MATERIAL, bom.finished_material_id)
            comp_node = make_node_id(NodeType.MATERIAL, bom.component_material_id)
            if fg_node in self.graph and comp_node in self.graph:
                self.graph.add_edge(
                    fg_node,
                    comp_node,
                    key=f"{EdgeType.DEPENDS_ON.value}:{bom.id}",
                    edge_type=EdgeType.DEPENDS_ON,
                    bom_id=bom.id,
                    quantity_per_unit=bom.quantity_per_unit,
                    unit=bom.unit,
                )

    def _add_purchase_order_edges(
        self,
        purchase_orders: Sequence[PurchaseOrder],
        additional_supply_links: Sequence[tuple[str, str]],
    ) -> None:
        active_pairs: set[tuple[str, str]] = set()
        for po in purchase_orders:
            po_node = self._add_node(
                NodeType.PURCHASE_ORDER,
                po.id,
                attributes={
                    "supplier_id": po.supplier_id,
                    "order_date": po.order_date,
                    "status": po.status,
                    "total_amount": po.total_amount,
                },
            )
            sup_node = make_node_id(NodeType.SUPPLIER, po.supplier_id)
            if sup_node in self.graph:
                self.graph.add_edge(
                    po_node,
                    sup_node,
                    key=f"{EdgeType.DEPENDS_ON.value}:{po.id}->{po.supplier_id}",
                    edge_type=EdgeType.DEPENDS_ON,
                    order_date=po.order_date,
                )
            for item in po.items:
                mat_node = make_node_id(NodeType.MATERIAL, item.material_id)
                if mat_node in self.graph:
                    self.graph.add_edge(
                        po_node,
                        mat_node,
                        key=f"{EdgeType.CONTAINS.value}:{po.id}:{item.item_number}",
                        edge_type=EdgeType.CONTAINS,
                        item_number=item.item_number,
                        quantity=item.quantity.value,
                        expected_delivery_date=item.expected_delivery_date,
                    )
                    if sup_node in self.graph:
                        active_pairs.add((po.supplier_id, item.material_id))
                        self.graph.add_edge(
                            sup_node,
                            mat_node,
                            key=f"{EdgeType.SUPPLIES.value}:{po.id}:{item.item_number}",
                            edge_type=EdgeType.SUPPLIES,
                            has_active_po=True,
                            po_id=po.id,
                        )

        for sup_id, mat_id in additional_supply_links:
            if (sup_id, mat_id) in active_pairs:
                continue
            sup_node = make_node_id(NodeType.SUPPLIER, sup_id)
            mat_node = make_node_id(NodeType.MATERIAL, mat_id)
            if sup_node in self.graph and mat_node in self.graph:
                self.graph.add_edge(
                    sup_node,
                    mat_node,
                    key=f"{EdgeType.SUPPLIES.value}:catalog:{sup_id}->{mat_id}",
                    edge_type=EdgeType.SUPPLIES,
                    has_active_po=False,
                )

    def _add_production_and_sales_edges(
        self,
        *,
        production_orders: Sequence[ProductionOrder],
        sales_orders: Sequence[SalesOrder],
        bills_of_materials: Sequence[BillOfMaterials],
    ) -> None:
        bom_by_fg: dict[str, list[BillOfMaterials]] = {}
        for bom in bills_of_materials:
            bom_by_fg.setdefault(bom.finished_material_id, []).append(bom)

        prod_by_fg: dict[str, list[ProductionOrder]] = {}
        for prod in production_orders:
            prod_by_fg.setdefault(prod.material_id, []).append(prod)
            prod_node = self._add_node(
                NodeType.PRODUCTION_ORDER,
                prod.id,
                attributes={
                    "facility_id": prod.facility_id,
                    "material_id": prod.material_id,
                    "target_quantity": prod.target_quantity.value,
                    "scheduled_start": prod.scheduled_start,
                    "due_date": prod.due_date,
                    "priority": prod.priority,
                    "status": prod.status,
                },
            )
            fac_node = make_node_id(NodeType.PRODUCTION_FACILITY, prod.facility_id)
            if fac_node in self.graph:
                self.graph.add_edge(
                    prod_node,
                    fac_node,
                    key=f"{EdgeType.DEPENDS_ON.value}:{prod.id}->{prod.facility_id}",
                    edge_type=EdgeType.DEPENDS_ON,
                )
            fg_node = make_node_id(NodeType.MATERIAL, prod.material_id)
            if fg_node in self.graph:
                self.graph.add_edge(
                    prod_node,
                    fg_node,
                    key=f"{EdgeType.PRODUCES.value}:{prod.id}",
                    edge_type=EdgeType.PRODUCES,
                    quantity=prod.target_quantity.value,
                    due_date=prod.due_date,
                )
            for bom in bom_by_fg.get(prod.material_id, ()):
                comp_node = make_node_id(NodeType.MATERIAL, bom.component_material_id)
                if comp_node in self.graph:
                    self.graph.add_edge(
                        prod_node,
                        comp_node,
                        key=f"{EdgeType.REQUIRES.value}:{prod.id}:{bom.component_material_id}",
                        edge_type=EdgeType.REQUIRES,
                        required_quantity=prod.target_quantity.value * bom.quantity_per_unit,
                        required_by=prod.scheduled_start,
                    )

        for so in sales_orders:
            so_node = self._add_node(
                NodeType.SALES_ORDER,
                so.id,
                attributes={
                    "customer_id": so.customer_id,
                    "material_id": so.material_id,
                    "ordered_quantity": so.ordered_quantity.value,
                    "total_revenue": so.ordered_quantity.value * so.unit_revenue.amount,
                    "due_date": so.due_date,
                    "late_penalty_per_day": so.late_penalty_per_day.amount,
                    "max_tolerable_delay_days": so.max_tolerable_delay_days,
                    "priority": so.priority,
                    "status": so.status,
                },
            )
            fg_node = make_node_id(NodeType.MATERIAL, so.material_id)
            if fg_node in self.graph:
                self.graph.add_edge(
                    so_node,
                    fg_node,
                    key=f"{EdgeType.REQUIRES.value}:{so.id}->{so.material_id}",
                    edge_type=EdgeType.REQUIRES,
                    required_quantity=so.ordered_quantity.value,
                    required_by=so.due_date,
                )
            cust_node = make_node_id(NodeType.CUSTOMER, so.customer_id)
            if cust_node in self.graph:
                self.graph.add_edge(
                    so_node,
                    cust_node,
                    key=f"{EdgeType.DELIVERS_TO.value}:{so.id}->{so.customer_id}",
                    edge_type=EdgeType.DELIVERS_TO,
                    due_date=so.due_date,
                )
            # Temporal linkage: production orders finishing at or reasonably near sales due_date
            for prod in sorted(prod_by_fg.get(so.material_id, ()), key=lambda p: p.due_date):
                slack_days = _days_between(prod.due_date, so.due_date)
                prod_node = make_node_id(NodeType.PRODUCTION_ORDER, prod.id)
                self.graph.add_edge(
                    prod_node,
                    so_node,
                    key=f"{EdgeType.FULFILLS.value}:{prod.id}->{so.id}",
                    edge_type=EdgeType.FULFILLS,
                    slack_days=slack_days,
                )

    def node_attrs(self, node_id: str) -> dict[str, Any]:
        """Return stored attributes for a node ID."""
        if node_id not in self.graph:
            raise KeyError(f"Node {node_id!r} not found in EnterpriseKnowledgeGraph")
        return dict(self.graph.nodes[node_id])


def _days_between(earlier: datetime, later: datetime) -> float:
    return (later - earlier).total_seconds() / 86400.0

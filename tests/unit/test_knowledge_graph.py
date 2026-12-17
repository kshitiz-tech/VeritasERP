"""Unit and deterministic twin validation tests for EnterpriseKnowledgeGraph."""

from datetime import UTC, datetime, timedelta

import pytest
from backend.domain import (
    BillOfMaterials,
    Customer,
    DisruptionEvent,
    DisruptionType,
    InventoryRecord,
    Material,
    MoneyAmount,
    ProductionFacility,
    ProductionOrder,
    PurchaseOrder,
    PurchaseOrderItem,
    QuantityWithUnit,
    SalesOrder,
    SourceProvenance,
    SourceSystemType,
    Supplier,
    Warehouse,
)
from backend.graph import (
    EdgeType,
    EnterpriseGraphAnalyzer,
    EnterpriseKnowledgeGraph,
    NodeType,
    make_node_id,
)
from backend.simulation.digital_twin import generate_synthetic_twin, load_twin_config


def _prov() -> SourceProvenance:
    return SourceProvenance(
        source_type=SourceSystemType.SYNTHETIC_TWIN,
        system_id="graph-test",
        endpoint="synthetic://graph-test",
        is_simulated=True,
    )


def _build_hand_worked_graph() -> tuple[EnterpriseKnowledgeGraph, datetime]:
    t0 = datetime(2026, 1, 1, tzinfo=UTC)
    prov = _prov()

    # Deliberately share raw ID "1000" across Supplier and Material to verify namespacing
    suppliers = [
        Supplier(
            id="1000",
            name="Primary Valve Corp",
            country="DE",
            reliability_score=0.92,
            base_lead_time_days=5.0,
            lead_time_std_days=1.5,
            switching_cost=MoneyAmount(amount=0.0),
            min_order_quantity=20.0,
            max_capacity_units=500.0,
            provenance=prov,
        ),
        Supplier(
            id="SUP-BACKUP",
            name="Backup Hydraulics",
            country="US",
            reliability_score=0.97,
            base_lead_time_days=6.0,
            lead_time_std_days=0.8,
            switching_cost=MoneyAmount(amount=1800.0),
            min_order_quantity=50.0,
            max_capacity_units=300.0,
            provenance=prov,
        ),
        Supplier(
            id="SUP-BANNED",
            name="Suspended Vendor",
            country="XX",
            reliability_score=0.5,
            base_lead_time_days=3.0,
            switching_cost=MoneyAmount(amount=200.0),
            min_order_quantity=10.0,
            max_capacity_units=100.0,
            is_eligible=False,
            provenance=prov,
        ),
    ]
    materials = [
        Material(
            id="1000",
            sku="SKU-VALVE",
            name="Control Valve",
            base_unit="EA",
            standard_unit_cost=MoneyAmount(amount=50.0),
            substitute_material_ids=("MAT-VALVE-ALT",),
            is_critical=True,
            provenance=prov,
        ),
        Material(
            id="MAT-VALVE-ALT",
            sku="SKU-VALVE-ALT",
            name="Substitute Valve",
            base_unit="EA",
            standard_unit_cost=MoneyAmount(amount=58.0),
            provenance=prov,
        ),
        Material(
            id="FG-PUMP",
            sku="SKU-FG-PUMP",
            name="Industrial Pump",
            base_unit="EA",
            standard_unit_cost=MoneyAmount(amount=500.0),
            is_critical=True,
            provenance=prov,
        ),
    ]
    warehouses = [
        Warehouse(
            id="WH-MAIN",
            name="Main Plant Warehouse",
            location="North",
            capacity_units=5000.0,
            holding_cost_per_unit_day=MoneyAmount(amount=0.10),
            provenance=prov,
        ),
        Warehouse(
            id="WH-EAST",
            name="East Hub",
            location="East",
            capacity_units=3000.0,
            holding_cost_per_unit_day=MoneyAmount(amount=0.15),
            provenance=prov,
        ),
    ]
    inventory = [
        InventoryRecord(
            id="INV-1",
            material_id="1000",
            warehouse_id="WH-MAIN",
            quantity_on_hand=QuantityWithUnit(value=100.0, unit="EA"),
            reserved_quantity=QuantityWithUnit(value=20.0, unit="EA"),
            provenance=prov,
        ),
        InventoryRecord(
            id="INV-2",
            material_id="MAT-VALVE-ALT",
            warehouse_id="WH-EAST",
            quantity_on_hand=QuantityWithUnit(value=40.0, unit="EA"),
            reserved_quantity=QuantityWithUnit(value=0.0, unit="EA"),
            provenance=prov,
        ),
    ]
    boms = [
        BillOfMaterials(
            id="BOM-1",
            finished_material_id="FG-PUMP",
            component_material_id="1000",
            quantity_per_unit=1.0,
            unit="EA",
            provenance=prov,
        )
    ]
    facilities = [
        ProductionFacility(
            id="PLANT-1",
            name="Assembly Line 1",
            daily_capacity_units=100.0,
            changeover_cost=MoneyAmount(amount=500.0),
            provenance=prov,
        )
    ]
    # PO arrives Day 5; PROD starts Day 7 (2-day nominal slack) and ends Day 10;
    # SO-FAST due Day 11 (1-day slack), SO-BUFFERED due Day 20 (10-day slack).
    purchase_orders = [
        PurchaseOrder(
            id="PO-4500001",
            supplier_id="1000",
            order_date=t0,
            items=(
                PurchaseOrderItem(
                    po_id="PO-4500001",
                    item_number="00010",
                    material_id="1000",
                    quantity=QuantityWithUnit(value=200.0, unit="EA"),
                    unit_price=MoneyAmount(amount=50.0),
                    expected_delivery_date=t0 + timedelta(days=5),
                    provenance=prov,
                ),
            ),
            provenance=prov,
        )
    ]
    prod_orders = [
        ProductionOrder(
            id="PROD-101",
            facility_id="PLANT-1",
            material_id="FG-PUMP",
            target_quantity=QuantityWithUnit(value=200.0, unit="EA"),
            scheduled_start=t0 + timedelta(days=7),
            due_date=t0 + timedelta(days=10),
            provenance=prov,
        )
    ]
    customers = [
        Customer(id="CUST-ALPHA", name="Alpha Corp", tier="STRATEGIC", provenance=prov),
        Customer(id="CUST-BETA", name="Beta LLC", tier="STANDARD", provenance=prov),
    ]
    sales_orders = [
        SalesOrder(
            id="SO-FAST",
            customer_id="CUST-ALPHA",
            material_id="FG-PUMP",
            ordered_quantity=QuantityWithUnit(value=150.0, unit="EA"),
            unit_revenue=MoneyAmount(amount=600.0),
            due_date=t0 + timedelta(days=11),
            late_penalty_per_day=MoneyAmount(amount=1200.0),
            max_tolerable_delay_days=6.0,
            provenance=prov,
        ),
        SalesOrder(
            id="SO-BUFFERED",
            customer_id="CUST-BETA",
            material_id="FG-PUMP",
            ordered_quantity=QuantityWithUnit(value=50.0, unit="EA"),
            unit_revenue=MoneyAmount(amount=500.0),
            due_date=t0 + timedelta(days=20),
            late_penalty_per_day=MoneyAmount(amount=300.0),
            max_tolerable_delay_days=8.0,
            provenance=prov,
        ),
    ]

    ekg = EnterpriseKnowledgeGraph.from_entities(
        suppliers=suppliers,
        materials=materials,
        warehouses=warehouses,
        inventory_records=inventory,
        bills_of_materials=boms,
        production_facilities=facilities,
        production_orders=prod_orders,
        purchase_orders=purchase_orders,
        customers=customers,
        sales_orders=sales_orders,
        additional_supply_links=[
            ("SUP-BACKUP", "1000"),
            ("SUP-BANNED", "1000"),
        ],
    )
    return ekg, t0


@pytest.mark.unit
def test_graph_edge_types_queries_and_namespacing() -> None:
    ekg, _ = _build_hand_worked_graph()
    analyzer = EnterpriseGraphAnalyzer(ekg)

    edge_types_present = {d["edge_type"] for _, _, d in ekg.graph.edges(data=True)}
    assert edge_types_present == set(EdgeType)

    # Supplier "1000" and Material "1000" remain distinct nodes
    assert make_node_id(NodeType.SUPPLIER, "1000") in ekg.graph
    assert make_node_id(NodeType.MATERIAL, "1000") in ekg.graph

    # Required domain queries
    assert analyzer.query_customer_orders_by_supplier("1000") == ("SO-BUFFERED", "SO-FAST")
    assert analyzer.query_production_orders_by_material("1000") == ("PROD-101",)

    sub_inv = analyzer.query_substitute_inventory("1000")
    assert [(o.material_id, o.warehouse_id, o.is_substitute_material) for o in sub_inv] == [
        ("1000", "WH-MAIN", False),
        ("MAT-VALVE-ALT", "WH-EAST", True),
    ]
    assert sub_inv[0].unrestricted_available == 80.0
    assert sub_inv[1].unrestricted_available == 40.0

    alts = analyzer.query_alternative_suppliers("1000", exclude_supplier_id="1000")
    assert [a.supplier_id for a in alts] == ["SUP-BACKUP"]
    assert analyzer.detect_cycles().has_cycles is False


@pytest.mark.unit
def test_temporal_slack_absorption_and_critical_path() -> None:
    ekg, t0 = _build_hand_worked_graph()
    analyzer = EnterpriseGraphAnalyzer(ekg)

    # 10-day delay on supplier "1000":
    # PO arrives Day 5 + 10 = Day 15. PROD-101 starts Day 7 (2-day slack) -> 8.0 days net delay.
    # SO-FAST due Day 11 (1-day slack from PROD end Day 10) -> 7.0 days net delay, slack = -7.0.
    # SO-BUFFERED due Day 20 (10-day slack from PROD end Day 10) -> 0.0 net delay, slack = +2.0!
    disruption = DisruptionEvent(
        id="DISR-GRAPH-1",
        disruption_type=DisruptionType.SUPPLIER_DELAY,
        severity=0.8,
        affected_entity_type="Supplier",
        affected_entity_id="1000",
        estimated_delay_days=10.0,
        description="10-day port congestion",
        reported_at=t0,
        provenance=_prov(),
    )
    res = analyzer.propagate_disruption(disruption)

    assert res.affected_purchase_orders == ("PO-4500001",)
    assert res.affected_materials == ("1000", "FG-PUMP")
    assert res.affected_production_orders == ("PROD-101",)
    assert res.affected_sales_orders == ("SO-BUFFERED", "SO-FAST")
    assert res.affected_customers == ("CUST-ALPHA", "CUST-BETA")
    assert res.total_revenue_at_risk == pytest.approx(150 * 600.0 + 50 * 500.0)
    assert res.max_daily_penalty_exposure == pytest.approx(1500.0)

    by_id = {n.node_id: n for n in res.impacted_nodes}
    assert by_id[make_node_id(NodeType.PRODUCTION_ORDER, "PROD-101")].propagated_delay_days == 8.0
    assert by_id[make_node_id(NodeType.SALES_ORDER, "SO-FAST")].propagated_delay_days == 7.0
    assert by_id[make_node_id(NodeType.SALES_ORDER, "SO-FAST")].slack_days == -7.0
    assert by_id[make_node_id(NodeType.SALES_ORDER, "SO-BUFFERED")].propagated_delay_days == 0.0
    assert by_id[make_node_id(NodeType.SALES_ORDER, "SO-BUFFERED")].slack_days == 2.0

    # Critical path must terminate at SO-FAST (worst negative slack & delay)
    assert res.critical_path_node_ids[-1] == make_node_id(NodeType.SALES_ORDER, "SO-FAST")
    assert res.critical_path_node_ids[0] == make_node_id(NodeType.SUPPLIER, "1000")

    # Verify BFS and DFS traversals both reach the same node set cleanly
    sup_node = make_node_id(NodeType.SUPPLIER, "1000")
    bfs_nodes = {nid for nid, _, _ in analyzer.bfs_downstream(sup_node)}
    dfs_nodes = {nid for nid, _, _ in analyzer.dfs_downstream(sup_node)}
    assert bfs_nodes == dfs_nodes == set(res.subgraph_nodes)

    sub = analyzer.extract_disruption_subgraph(disruption)
    assert len(sub.nodes) == len(res.subgraph_nodes)

    # Depth-limited BFS/DFS and facility outage propagation
    bfs_hop1 = analyzer.bfs_downstream(sup_node, max_depth=1)
    dfs_hop1 = analyzer.dfs_downstream(sup_node, max_depth=1)
    assert {nid for nid, _, _ in bfs_hop1} == {nid for nid, _, _ in dfs_hop1}
    assert all(depth <= 1 for _, depth, _ in dfs_hop1)

    fac_disr = DisruptionEvent(
        id="DISR-FAC-1",
        disruption_type=DisruptionType.FACILITY_OUTAGE,
        severity=0.9,
        affected_entity_type="ProductionFacility",
        affected_entity_id="PLANT-1",
        estimated_delay_days=4.0,
        capacity_reduction_fraction=0.5,
        description="Line 1 maintenance outage",
        reported_at=t0,
        provenance=_prov(),
    )
    fac_res = analyzer.propagate_disruption(fac_disr)
    assert fac_res.affected_production_orders == ("PROD-101",)
    assert "SO-FAST" in fac_res.affected_sales_orders


@pytest.mark.unit
def test_cycle_detection_and_missing_node_errors() -> None:
    t0 = datetime(2026, 1, 1, tzinfo=UTC)
    prov = _prov()
    m1 = Material(
        id="M1",
        sku="S1",
        name="Part 1",
        base_unit="EA",
        standard_unit_cost=MoneyAmount(amount=10.0),
        provenance=prov,
    )
    m2 = Material(
        id="M2",
        sku="S2",
        name="Part 2",
        base_unit="EA",
        standard_unit_cost=MoneyAmount(amount=10.0),
        provenance=prov,
    )
    boms = [
        BillOfMaterials(
            id="B1",
            finished_material_id="M1",
            component_material_id="M2",
            quantity_per_unit=1.0,
            unit="EA",
            provenance=prov,
        ),
        BillOfMaterials(
            id="B2",
            finished_material_id="M2",
            component_material_id="M1",
            quantity_per_unit=1.0,
            unit="EA",
            provenance=prov,
        ),
    ]
    ekg = EnterpriseKnowledgeGraph.from_entities(materials=[m1, m2], bills_of_materials=boms)
    analyzer = EnterpriseGraphAnalyzer(ekg)

    cycles = analyzer.detect_cycles()
    assert cycles.has_cycles is True
    assert len(cycles.bom_cycles) == 1

    disr = DisruptionEvent(
        id="D-CYC",
        disruption_type=DisruptionType.INVENTORY_SHORTAGE,
        severity=0.6,
        affected_entity_type="Material",
        affected_entity_id="M1",
        estimated_delay_days=3.0,
        description="Cyclic BOM stress check",
        reported_at=t0,
        provenance=prov,
    )
    prop = analyzer.propagate_disruption(disr)
    assert len(prop.cycles_detected) == 1

    with pytest.raises(KeyError):
        analyzer.bfs_downstream("Supplier:DOES-NOT-EXIST")
    with pytest.raises(KeyError):
        analyzer.query_alternative_suppliers("NO-SUCH-MAT")
    with pytest.raises(KeyError):
        analyzer.propagate_disruption(disr.model_copy(update={"affected_entity_type": "Unknown"}))


@pytest.mark.unit
@pytest.mark.parametrize("config_name", ["small_v1", "medium_v1"])
def test_graph_reasoning_on_synthetic_twin(config_name: str) -> None:
    twin = generate_synthetic_twin(load_twin_config(config_name), seed=42).observable_state
    ekg = EnterpriseKnowledgeGraph.from_observable_state(twin)
    analyzer = EnterpriseGraphAnalyzer(ekg)

    assert analyzer.detect_cycles().has_cycles is False
    assert len(twin.disruption_events) == 1
    result_a = analyzer.propagate_disruption(twin.disruption_events[0])
    result_b = analyzer.propagate_disruption(twin.disruption_events[0])

    assert result_a == result_b
    assert len(result_a.affected_materials) >= 1
    assert len(result_a.affected_production_orders) >= 1
    assert len(result_a.affected_sales_orders) >= 1
    assert result_a.total_revenue_at_risk > 0.0

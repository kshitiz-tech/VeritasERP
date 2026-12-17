"""Deterministic graph traversal, disruption propagation, critical path, and domain queries."""

from collections import deque
from datetime import datetime, timedelta
from typing import Any

import networkx as nx

from backend.domain.decisions import DisruptionEvent
from backend.graph.builder import EnterpriseKnowledgeGraph
from backend.graph.schema import (
    AlternativeSupplierOption,
    CycleDetectionResult,
    DisruptionPropagationResult,
    EdgeType,
    ImpactedNode,
    NodeType,
    SubstituteInventoryOption,
    make_node_id,
)


class EnterpriseGraphAnalyzer:
    """Deterministic reasoning engine over an EnterpriseKnowledgeGraph."""

    def __init__(self, knowledge_graph: EnterpriseKnowledgeGraph) -> None:
        self._ekg = knowledge_graph
        self._g = knowledge_graph.graph

    def build_impact_graph(self) -> nx.DiGraph:
        """Build directed causal-impact graph where u -> v means disruption at u affects v."""
        impact: nx.DiGraph = nx.DiGraph()
        for node_id, attrs in self._g.nodes(data=True):
            impact.add_node(node_id, **attrs)

        for u, v, data in self._g.edges(data=True):
            etype: EdgeType = data["edge_type"]
            u_type: NodeType = self._g.nodes[u]["node_type"]
            v_type: NodeType = self._g.nodes[v]["node_type"]
            attrs = {**data, "edge_type": etype.value}

            # Causal impact direction depends cleanly on domain relationship semantics:
            if etype == EdgeType.DEPENDS_ON and (
                (u_type == NodeType.PURCHASE_ORDER and v_type == NodeType.SUPPLIER)
                or (u_type == NodeType.MATERIAL and v_type == NodeType.MATERIAL)
                or (u_type == NodeType.PRODUCTION_ORDER and v_type == NodeType.PRODUCTION_FACILITY)
            ):
                # Disruption at v (supplier / component / facility) impacts u (PO / parent / prod)
                impact.add_edge(v, u, **attrs)
            elif etype == EdgeType.CONTAINS and u_type == NodeType.PURCHASE_ORDER:
                # Delayed PO impacts contained material
                impact.add_edge(u, v, **attrs)
            elif etype == EdgeType.STORED_AT and u_type == NodeType.MATERIAL:
                # Warehouse outage impacts material stored there
                impact.add_edge(v, u, **attrs)
            elif etype == EdgeType.REQUIRES and v_type == NodeType.MATERIAL:
                # Material shortage impacts requiring ProductionOrder or SalesOrder
                impact.add_edge(v, u, **attrs)
            elif etype in (EdgeType.PRODUCES, EdgeType.FULFILLS, EdgeType.DELIVERS_TO):
                impact.add_edge(u, v, **attrs)

        return impact

    def bfs_downstream(
        self,
        start_node_id: str,
        *,
        max_depth: int | None = None,
    ) -> list[tuple[str, int, tuple[str, ...]]]:
        """Deterministic breadth-first traversal of causal downstream impact."""
        impact = self.build_impact_graph()
        if start_node_id not in impact:
            raise KeyError(f"Start node {start_node_id!r} not in graph")

        visited: set[str] = {start_node_id}
        queue: deque[tuple[str, int, tuple[str, ...]]] = deque(
            [(start_node_id, 0, (start_node_id,))]
        )
        ordered: list[tuple[str, int, tuple[str, ...]]] = []

        while queue:
            current, depth, path = queue.popleft()
            ordered.append((current, depth, path))
            if max_depth is not None and depth >= max_depth:
                continue
            for neighbor in sorted(impact.successors(current)):
                if neighbor not in visited:
                    visited.add(neighbor)
                    queue.append((neighbor, depth + 1, (*path, neighbor)))
        return ordered

    def dfs_downstream(
        self,
        start_node_id: str,
        *,
        max_depth: int | None = None,
    ) -> list[tuple[str, int, tuple[str, ...]]]:
        """Deterministic depth-first traversal of causal downstream impact."""
        impact = self.build_impact_graph()
        if start_node_id not in impact:
            raise KeyError(f"Start node {start_node_id!r} not in graph")

        visited: set[str] = set()
        ordered: list[tuple[str, int, tuple[str, ...]]] = []

        def _visit(node: str, depth: int, path: tuple[str, ...]) -> None:
            visited.add(node)
            ordered.append((node, depth, path))
            if max_depth is not None and depth >= max_depth:
                return
            for neighbor in sorted(impact.successors(node)):
                if neighbor not in visited:
                    _visit(neighbor, depth + 1, (*path, neighbor))

        _visit(start_node_id, 0, (start_node_id,))
        return ordered

    def detect_cycles(self) -> CycleDetectionResult:
        """Detect structural cycles in BOM hierarchy and full impact propagation graph."""
        bom_graph: nx.DiGraph = nx.DiGraph()
        for u, v, data in self._g.edges(data=True):
            if (
                data.get("edge_type") == EdgeType.DEPENDS_ON
                and self._g.nodes[u]["node_type"] == NodeType.MATERIAL
                and self._g.nodes[v]["node_type"] == NodeType.MATERIAL
            ):
                bom_graph.add_edge(u, v)

        bom_cycles = tuple(sorted(tuple(c) for c in nx.simple_cycles(bom_graph)))
        impact = self.build_impact_graph()
        impact_cycles = tuple(sorted(tuple(c) for c in nx.simple_cycles(impact)))
        return CycleDetectionResult(
            has_cycles=bool(bom_cycles or impact_cycles),
            bom_cycles=bom_cycles,
            impact_cycles=impact_cycles,
        )

    def propagate_disruption(self, disruption: DisruptionEvent) -> DisruptionPropagationResult:
        """Propagate disruption downstream with temporal slack and critical path analysis."""
        source_node_id = _resolve_disruption_source_node(disruption)
        impact = self.build_impact_graph()
        if source_node_id not in impact:
            raise KeyError(
                f"Disrupted entity {source_node_id!r} does not exist in EnterpriseKnowledgeGraph"
            )

        bfs_entries = self.bfs_downstream(source_node_id)
        reachable_ids = [nid for nid, _, _ in bfs_entries]
        sub: nx.DiGraph = impact.subgraph(reachable_ids).copy()
        cycles = tuple(sorted(tuple(c) for c in nx.simple_cycles(sub)))

        # Compute temporal delay & slack propagation over reachable DAG (break cycles safely if any)
        dag = sub.copy()
        for cycle in cycles:
            if len(cycle) >= 2 and dag.has_edge(cycle[-1], cycle[0]):
                dag.remove_edge(cycle[-1], cycle[0])

        delay_by_node: dict[str, float] = {nid: 0.0 for nid in reachable_ids}
        slack_by_node: dict[str, float | None] = {nid: None for nid in reachable_ids}
        nominal_time_by_node: dict[str, datetime | None] = {nid: None for nid in reachable_ids}
        impact_time_by_node: dict[str, datetime | None] = {nid: None for nid in reachable_ids}
        pred_critical: dict[str, str | None] = {nid: None for nid in reachable_ids}

        delay_by_node[source_node_id] = disruption.estimated_delay_days
        nominal_time_by_node[source_node_id] = disruption.reported_at
        impact_time_by_node[source_node_id] = disruption.reported_at + timedelta(
            days=disruption.estimated_delay_days
        )

        for u in nx.topological_sort(dag):
            u_delay = delay_by_node.get(u, 0.0)
            u_nominal_time = nominal_time_by_node.get(u)
            for v in sorted(dag.successors(u)):
                edge_data = dag.edges[u, v]
                edge_slack, net_delay, v_nominal_dt, v_impact_dt = _compute_temporal_transfer(
                    u_delay=u_delay,
                    u_nominal_time=u_nominal_time,
                    u_attrs=dag.nodes[u],
                    v_attrs=dag.nodes[v],
                    edge_data=edge_data,
                )
                if net_delay > delay_by_node[v] or (
                    net_delay == delay_by_node[v] and pred_critical[v] is None
                ):
                    delay_by_node[v] = net_delay
                    slack_by_node[v] = edge_slack
                    nominal_time_by_node[v] = v_nominal_dt
                    impact_time_by_node[v] = v_impact_dt
                    pred_critical[v] = u
                elif edge_slack is not None and (
                    slack_by_node[v] is None or edge_slack < slack_by_node[v]  # type: ignore[operator]
                ):
                    slack_by_node[v] = edge_slack

        # Identify critical terminal node (worst delay / lowest slack among SalesOrders)
        critical_path = _reconstruct_critical_path(
            reachable_ids=reachable_ids,
            dag=dag,
            delay_by_node=delay_by_node,
            slack_by_node=slack_by_node,
            pred_critical=pred_critical,
            source_node_id=source_node_id,
        )
        critical_set = set(critical_path)

        # Dependency importance scoring (combines downstream revenue weight + centrality)
        importance_scores = _compute_importance_scores(sub, source_node_id, delay_by_node)

        hop_map = {nid: hop for nid, hop, _ in bfs_entries}
        path_map = {nid: path for nid, _, path in bfs_entries}

        impacted_nodes: list[ImpactedNode] = []
        affected_materials: list[str] = []
        affected_pos: list[str] = []
        affected_prods: list[str] = []
        affected_sos: list[str] = []
        affected_customers: list[str] = []
        total_revenue = 0.0
        max_daily_penalty = 0.0

        for nid in reachable_ids:
            attrs = dag.nodes[nid]
            ntype: NodeType = attrs["node_type"]
            eid: str = attrs["entity_id"]
            if nid != source_node_id:
                if ntype == NodeType.MATERIAL:
                    affected_materials.append(eid)
                elif ntype == NodeType.PURCHASE_ORDER:
                    affected_pos.append(eid)
                elif ntype == NodeType.PRODUCTION_ORDER:
                    affected_prods.append(eid)
                elif ntype == NodeType.SALES_ORDER:
                    affected_sos.append(eid)
                    total_revenue += float(attrs.get("total_revenue", 0.0))
                    max_daily_penalty += float(attrs.get("late_penalty_per_day", 0.0))
                elif ntype == NodeType.CUSTOMER:
                    affected_customers.append(eid)

            raw_slack = slack_by_node[nid]
            impacted_nodes.append(
                ImpactedNode(
                    node_id=nid,
                    entity_id=eid,
                    node_type=ntype,
                    hop_distance=hop_map[nid],
                    causal_path=path_map[nid],
                    propagated_delay_days=round(delay_by_node[nid], 4),
                    slack_days=(round(raw_slack, 4) if raw_slack is not None else None),
                    earliest_impact_time=impact_time_by_node[nid],
                    importance_score=importance_scores[nid],
                    is_on_critical_path=(nid in critical_set),
                )
            )

        sub_edges = tuple(
            sorted((u, v, str(d.get("edge_type", ""))) for u, v, d in sub.edges(data=True))
        )

        return DisruptionPropagationResult(
            disruption_id=disruption.id,
            source_node_id=source_node_id,
            impacted_nodes=tuple(impacted_nodes),
            affected_materials=tuple(sorted(affected_materials)),
            affected_purchase_orders=tuple(sorted(affected_pos)),
            affected_production_orders=tuple(sorted(affected_prods)),
            affected_sales_orders=tuple(sorted(affected_sos)),
            affected_customers=tuple(sorted(affected_customers)),
            critical_path_node_ids=critical_path,
            max_propagated_delay_days=round(max(delay_by_node.values(), default=0.0), 4),
            total_revenue_at_risk=round(total_revenue, 2),
            max_daily_penalty_exposure=round(max_daily_penalty, 2),
            cycles_detected=cycles,
            subgraph_nodes=tuple(sorted(reachable_ids)),
            subgraph_edges=sub_edges,
        )

    def extract_disruption_subgraph(self, disruption: DisruptionEvent) -> nx.DiGraph:
        """Return the causal impact subgraph rooted at the disrupted entity."""
        source_node_id = _resolve_disruption_source_node(disruption)
        impact = self.build_impact_graph()
        reachable = [nid for nid, _, _ in self.bfs_downstream(source_node_id)]
        return impact.subgraph(reachable).copy()

    def query_customer_orders_by_supplier(self, supplier_id: str) -> tuple[str, ...]:
        """Return sorted SalesOrder IDs downstream of a given Supplier."""
        sup_node = make_node_id(NodeType.SUPPLIER, supplier_id)
        entries = self.bfs_downstream(sup_node)
        return tuple(
            sorted(
                self._g.nodes[nid]["entity_id"]
                for nid, _, _ in entries
                if self._g.nodes[nid]["node_type"] == NodeType.SALES_ORDER
            )
        )

    def query_production_orders_by_material(self, material_id: str) -> tuple[str, ...]:
        """Return sorted ProductionOrder IDs impacted by a delayed or short Material."""
        mat_node = make_node_id(NodeType.MATERIAL, material_id)
        entries = self.bfs_downstream(mat_node)
        return tuple(
            sorted(
                self._g.nodes[nid]["entity_id"]
                for nid, _, _ in entries
                if self._g.nodes[nid]["node_type"] == NodeType.PRODUCTION_ORDER
            )
        )

    def query_substitute_inventory(self, material_id: str) -> tuple[SubstituteInventoryOption, ...]:
        """Return warehouses holding stock for material_id or its approved substitutes."""
        mat_node = make_node_id(NodeType.MATERIAL, material_id)
        if mat_node not in self._g:
            raise KeyError(f"Material {material_id!r} not found in graph")

        substitutes: tuple[str, ...] = tuple(
            self._g.nodes[mat_node].get("substitute_material_ids", ())
        )
        candidate_materials: list[tuple[str, bool]] = [(material_id, False)] + [
            (sub_id, True) for sub_id in substitutes
        ]

        options: list[SubstituteInventoryOption] = []
        for cand_mat_id, is_sub in candidate_materials:
            cand_node = make_node_id(NodeType.MATERIAL, cand_mat_id)
            if cand_node not in self._g:
                continue
            for _, wh_node, data in self._g.out_edges(cand_node, data=True):
                if data.get("edge_type") != EdgeType.STORED_AT:
                    continue
                available = float(data.get("unrestricted_available", 0.0))
                if available <= 0.0:
                    continue
                wh_attrs = self._g.nodes[wh_node]
                options.append(
                    SubstituteInventoryOption(
                        material_id=cand_mat_id,
                        is_substitute_material=is_sub,
                        warehouse_id=str(wh_attrs["entity_id"]),
                        warehouse_name=str(wh_attrs["name"]),
                        unrestricted_available=available,
                        holding_cost_per_unit_day=float(
                            wh_attrs.get("holding_cost_per_unit_day", 0.0)
                        ),
                        completeness_score=float(data.get("completeness_score", 1.0)),
                    )
                )
        return tuple(
            sorted(
                options,
                key=lambda o: (o.is_substitute_material, -o.unrestricted_available, o.warehouse_id),
            )
        )

    def query_alternative_suppliers(
        self,
        material_id: str,
        *,
        exclude_supplier_id: str | None = None,
    ) -> tuple[AlternativeSupplierOption, ...]:
        """Return eligible alternative suppliers connected to material_id via SUPPLIES."""
        mat_node = make_node_id(NodeType.MATERIAL, material_id)
        if mat_node not in self._g:
            raise KeyError(f"Material {material_id!r} not found in graph")

        by_supplier: dict[str, AlternativeSupplierOption] = {}
        for sup_node, _, data in self._g.in_edges(mat_node, data=True):
            if data.get("edge_type") != EdgeType.SUPPLIES:
                continue
            sup_attrs = self._g.nodes[sup_node]
            sup_id = str(sup_attrs["entity_id"])
            if exclude_supplier_id and sup_id == exclude_supplier_id:
                continue
            if not bool(sup_attrs.get("is_eligible", True)):
                continue
            has_po = bool(data.get("has_active_po", False))
            existing = by_supplier.get(sup_id)
            if existing is not None:
                if has_po and not existing.has_active_po:
                    by_supplier[sup_id] = existing.model_copy(update={"has_active_po": True})
                continue
            by_supplier[sup_id] = AlternativeSupplierOption(
                supplier_id=sup_id,
                supplier_name=str(sup_attrs["name"]),
                material_id=material_id,
                lead_time_days=float(sup_attrs["base_lead_time_days"]),
                lead_time_std_days=float(sup_attrs.get("lead_time_std_days", 0.0)),
                reliability_score=float(sup_attrs["reliability_score"]),
                switching_cost=float(sup_attrs["switching_cost"]),
                min_order_quantity=float(sup_attrs["min_order_quantity"]),
                max_capacity_units=float(sup_attrs["max_capacity_units"]),
                has_active_po=has_po,
            )
        return tuple(
            sorted(
                by_supplier.values(),
                key=lambda s: (s.lead_time_days, s.switching_cost, s.supplier_id),
            )
        )


def _resolve_disruption_source_node(disruption: DisruptionEvent) -> str:
    type_map = {
        "Supplier": NodeType.SUPPLIER,
        "Material": NodeType.MATERIAL,
        "Warehouse": NodeType.WAREHOUSE,
        "PurchaseOrder": NodeType.PURCHASE_ORDER,
        "ProductionFacility": NodeType.PRODUCTION_FACILITY,
        "ProductionOrder": NodeType.PRODUCTION_ORDER,
        "SalesOrder": NodeType.SALES_ORDER,
        "Customer": NodeType.CUSTOMER,
    }
    if disruption.affected_entity_type not in type_map:
        raise KeyError(
            f"Unsupported affected_entity_type {disruption.affected_entity_type!r} for graph query"
        )
    return make_node_id(type_map[disruption.affected_entity_type], disruption.affected_entity_id)


def _compute_temporal_transfer(
    *,
    u_delay: float,
    u_nominal_time: datetime | None,
    u_attrs: dict[str, Any],
    v_attrs: dict[str, Any],
    edge_data: dict[str, Any],
) -> tuple[float | None, float, datetime | None, datetime | None]:
    """Propagate delay across a causal edge without double-counting schedule slack."""
    edge_type = str(edge_data.get("edge_type", ""))
    nominal_slack: float | None = None
    v_nominal_dt: datetime | None = u_nominal_time

    if edge_type == EdgeType.CONTAINS.value:
        expected_dt = edge_data.get("expected_delivery_date")
        if isinstance(expected_dt, datetime):
            v_nominal_dt = expected_dt
    elif edge_type == EdgeType.REQUIRES.value:
        req_by = edge_data.get("required_by")
        if isinstance(req_by, datetime):
            if isinstance(u_nominal_time, datetime):
                nominal_slack = (req_by - u_nominal_time).total_seconds() / 86400.0
            v_nominal_dt = v_attrs.get("due_date") or req_by
    elif edge_type == EdgeType.FULFILLS.value:
        raw_slack = edge_data.get("slack_days")
        if raw_slack is not None:
            nominal_slack = float(raw_slack)
        so_due = v_attrs.get("due_date")
        if isinstance(so_due, datetime):
            v_nominal_dt = so_due
    elif edge_type == EdgeType.DELIVERS_TO.value:
        so_due = u_attrs.get("due_date")
        if isinstance(so_due, datetime):
            v_nominal_dt = so_due

    effective_slack: float | None
    if nominal_slack is not None and nominal_slack > 0.0:
        net_delay = max(0.0, u_delay - nominal_slack)
        effective_slack = nominal_slack - u_delay
    else:
        net_delay = u_delay
        effective_slack = (nominal_slack - u_delay) if nominal_slack is not None else None

    v_impact_dt = (
        v_nominal_dt + timedelta(days=net_delay) if isinstance(v_nominal_dt, datetime) else None
    )
    return effective_slack, net_delay, v_nominal_dt, v_impact_dt


def _reconstruct_critical_path(
    *,
    reachable_ids: list[str],
    dag: nx.DiGraph,
    delay_by_node: dict[str, float],
    slack_by_node: dict[str, float | None],
    pred_critical: dict[str, str | None],
    source_node_id: str,
) -> tuple[str, ...]:
    """Identify highest-risk critical path from disruption source to terminal impact node."""
    if len(reachable_ids) <= 1:
        return (source_node_id,)

    def _terminal_score(nid: str) -> tuple[int, float, float, float]:
        attrs = dag.nodes[nid]
        is_sales = 1 if attrs["node_type"] == NodeType.SALES_ORDER else 0
        delay = delay_by_node.get(nid, 0.0)
        slack_val: float | None = slack_by_node.get(nid)
        neg_slack = -(slack_val if slack_val is not None else 0.0)
        revenue = float(attrs.get("total_revenue", 0.0))
        return (is_sales, delay, neg_slack, revenue)

    candidates = [nid for nid in reachable_ids if nid != source_node_id]
    target = max(candidates, key=_terminal_score)
    path: list[str] = []
    cur: str | None = target
    seen: set[str] = set()
    while cur is not None and cur not in seen:
        path.append(cur)
        seen.add(cur)
        if cur == source_node_id:
            break
        cur = pred_critical.get(cur)
    path.reverse()
    return tuple(path)


def _compute_importance_scores(
    sub: nx.DiGraph,
    source_node_id: str,
    delay_by_node: dict[str, float],
) -> dict[str, float]:
    """Score structural & revenue importance in [0.0, 1.0] for each impacted node."""
    if len(sub) <= 1:
        return {source_node_id: 1.0}
    total_rev = sum(
        float(d.get("total_revenue", 0.0))
        for _, d in sub.nodes(data=True)
        if d["node_type"] == NodeType.SALES_ORDER
    )
    max_delay = max(delay_by_node.values(), default=1.0) or 1.0
    betweenness: dict[str, float] = nx.betweenness_centrality(sub, normalized=True)

    scores: dict[str, float] = {}
    for nid, _attrs in sub.nodes(data=True):
        if nid == source_node_id:
            scores[nid] = 1.0
            continue
        desc_rev = 0.0
        for desc in nx.descendants(sub, nid) | {nid}:
            desc_attrs = sub.nodes[desc]
            if desc_attrs["node_type"] == NodeType.SALES_ORDER:
                desc_rev += float(desc_attrs.get("total_revenue", 0.0))
        rev_share = (desc_rev / total_rev) if total_rev > 0.0 else 0.0
        delay_ratio = min(1.0, delay_by_node.get(nid, 0.0) / max_delay)
        cent = float(betweenness.get(nid, 0.0))
        raw = 0.55 * rev_share + 0.25 * delay_ratio + 0.20 * cent
        scores[nid] = round(min(1.0, max(0.0, raw)), 4)
    return scores

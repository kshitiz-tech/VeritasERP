import { useMemo, useState } from "react";
import { Card, CardHeader, FlexBox, MessageStrip, Tag, Title } from "@ui5/webcomponents-react";
import { OperatingModeBadge } from "../components/Badges";
import type { GraphImpactResponse, GraphNodeView } from "../types/veritas";

const EDGE_COLORS: Record<string, string> = {
  SUPPLIES: "#0a6ed1",
  CONTAINS: "#475569",
  REQUIRES: "#d97706",
  PRODUCES: "#107e3e",
  FULFILLS: "#7c3aed",
  DELIVERS_TO: "#bb0000",
  DEPENDS_ON: "#0891b2",
};

export function DependencyGraphPage({ data }: { data: GraphImpactResponse }) {
  const [selectedId, setSelectedId] = useState<string>(data.propagation.source_node_id);
  const [criticalOnly, setCriticalOnly] = useState(false);

  const visibleNodes = useMemo(
    () =>
      criticalOnly
        ? data.nodes.filter((n) => n.is_on_critical_path || n.is_source)
        : data.nodes,
    [criticalOnly, data.nodes],
  );
  const visibleIds = useMemo(() => new Set(visibleNodes.map((n) => n.node_id)), [visibleNodes]);

  const layout = useMemo(() => {
    const byHop = new Map<number, GraphNodeView[]>();
    for (const node of visibleNodes) {
      const hop = node.hop_distance ?? 0;
      const list = byHop.get(hop) ?? [];
      list.push(node);
      byHop.set(hop, list);
    }
    const hops = Array.from(byHop.keys()).sort((a, b) => a - b);
    const coords = new Map<string, { x: number; y: number }>();
    const colWidth = 225;
    const rowHeight = 84;
    let maxRows = 1;
    hops.forEach((hop, colIdx) => {
      const list = byHop.get(hop) ?? [];
      maxRows = Math.max(maxRows, list.length);
      list.forEach((node, rowIdx) => {
        coords.set(node.node_id, {
          x: 115 + colIdx * colWidth,
          y: 78 + rowIdx * rowHeight,
        });
      });
    });
    return {
      hops,
      coords,
      colWidth,
      width: Math.max(820, hops.length * colWidth + 140),
      height: Math.max(330, maxRows * rowHeight + 100),
    };
  }, [visibleNodes]);

  const selectedNode = data.nodes.find((n) => n.node_id === selectedId) ?? data.nodes[0];

  return (
    <div className="page-grid">
      <div className="page-hero">
        <div>
          <Title level="H3">Enterprise Knowledge Graph & Temporal Ripple Impact</Title>
          <p className="muted">
            Affected Sales Orders: {data.propagation.affected_sales_orders.join(", ") || "None"} ·
            Revenue at Risk: ${data.propagation.total_revenue_at_risk.toLocaleString()} · Daily
            Penalty Exposure: ${data.propagation.max_daily_penalty_exposure.toLocaleString()}/d
          </p>
        </div>
        <FlexBox alignItems="Center" style={{ gap: "0.5rem" }}>
          <OperatingModeBadge mode={data.operating_mode} />
          <Tag colorScheme={data.propagation.cycles_detected.length === 0 ? "8" : "2"}>
            {data.propagation.cycles_detected.length === 0
              ? "DAG ACYCLIC VERIFIED"
              : `${data.propagation.cycles_detected.length} CYCLES`}
          </Tag>
        </FlexBox>
      </div>

      <Card
        header={
          <CardHeader
            titleText="Interactive Causal Impact Subgraph"
            subtitleText="Click any node to inspect propagated delay, temporal slack, and importance centrality"
          />
        }
      >
        <div className="card-body">
          <FlexBox alignItems="Center" justifyContent="SpaceBetween" wrap="Wrap" style={{ marginBottom: "0.75rem", gap: "0.5rem" }}>
            <div className="tab-strip" style={{ marginBottom: 0 }}>
              <button
                type="button"
                className={`tab-btn ${!criticalOnly ? "active" : ""}`}
                onClick={() => setCriticalOnly(false)}
              >
                Full Impact Subgraph ({data.nodes.length} nodes)
              </button>
              <button
                type="button"
                className={`tab-btn ${criticalOnly ? "active" : ""}`}
                onClick={() => setCriticalOnly(true)}
              >
                Critical Path Only ({data.propagation.critical_path_node_ids.length} nodes)
              </button>
            </div>
            <FlexBox wrap="Wrap" style={{ gap: "0.4rem" }}>
              {Object.entries(EDGE_COLORS).map(([etype, col]) => (
                <span key={etype} className="mono" style={{ fontSize: "0.74rem", color: col }}>
                  ● {etype}
                </span>
              ))}
            </FlexBox>
          </FlexBox>

          <div style={{ overflowX: "auto" }}>
            <svg
              width={layout.width}
              height={layout.height}
              style={{ background: "#f7fafe", borderRadius: 10, border: "1px solid #dce3ec" }}
            >
              <defs>
                <marker id="arrow" markerWidth="8" markerHeight="8" refX="7" refY="3" orient="auto">
                  <path d="M0,0 L0,6 L8,3 z" fill="#475569" />
                </marker>
              </defs>
              {layout.hops.map((hop, colIdx) => (
                <text
                  key={`hop-hdr-${hop}`}
                  x={115 + colIdx * layout.colWidth}
                  y={26}
                  textAnchor="middle"
                  fontSize={11}
                  fontWeight={700}
                  fill="#475569"
                >
                  HOP {hop}
                </text>
              ))}
              {data.edges
                .filter((e) => visibleIds.has(e.source) && visibleIds.has(e.target))
                .map((e, i) => {
                  const s = layout.coords.get(e.source);
                  const t = layout.coords.get(e.target);
                  if (!s || !t) return null;
                  const strokeCol = EDGE_COLORS[e.edge_type] ?? "#64748b";
                  return (
                    <g key={`${e.source}-${e.target}-${i}`}>
                      <line
                        x1={s.x + 76}
                        y1={s.y}
                        x2={t.x - 82}
                        y2={t.y}
                        stroke={strokeCol}
                        strokeWidth={2}
                        markerEnd="url(#arrow)"
                      />
                      <text
                        x={(s.x + t.x) / 2}
                        y={(s.y + t.y) / 2 - 7}
                        fontSize={10}
                        fill={strokeCol}
                        fontWeight={600}
                        textAnchor="middle"
                      >
                        {e.edge_type}
                      </text>
                    </g>
                  );
                })}
              {visibleNodes.map((node) => {
                const pos = layout.coords.get(node.node_id);
                if (!pos) return null;
                const isSelected = node.node_id === selectedNode?.node_id;
                const fill = node.is_source
                  ? "#fde8e8"
                  : node.is_on_critical_path
                    ? "#fff4e5"
                    : "#ffffff";
                const stroke = isSelected
                  ? "#0a6ed1"
                  : node.is_on_critical_path
                    ? "#d97706"
                    : "#94a3b8";
                return (
                  <g
                    key={node.node_id}
                    transform={`translate(${pos.x - 76}, ${pos.y - 26})`}
                    style={{ cursor: "pointer" }}
                    onClick={() => setSelectedId(node.node_id)}
                  >
                    <rect
                      width={152}
                      height={52}
                      rx={8}
                      fill={fill}
                      stroke={stroke}
                      strokeWidth={isSelected ? 2.8 : 1.6}
                    />
                    <text x={76} y={20} textAnchor="middle" fontSize={11.5} fontWeight={700} fill="#0f172a">
                      {node.entity_id}
                    </text>
                    <text x={76} y={37} textAnchor="middle" fontSize={10} fill="#475569">
                      {node.node_type} · +{node.propagated_delay_days}d
                    </text>
                  </g>
                );
              })}
            </svg>
          </div>
        </div>
      </Card>

      {selectedNode && (
        <MessageStrip design="Information" hideCloseButton>
          <strong>Inspected Node {selectedNode.node_id}</strong> — Hop:{" "}
          {selectedNode.hop_distance ?? 0} | Propagated Delay: +{selectedNode.propagated_delay_days}d |
          Temporal Slack:{" "}
          {selectedNode.slack_days !== null ? `${selectedNode.slack_days}d` : "N/A"} |
          Importance Score: {selectedNode.importance_score.toFixed(3)}{" "}
          {selectedNode.is_on_critical_path ? "· ON CRITICAL PATH" : ""}
        </MessageStrip>
      )}

      <Card header={<CardHeader titleText="Critical Path & Downstream Slack Waterfall" />}>
        <div className="card-body">
          <table className="data-table">
            <thead>
              <tr>
                <th>Node</th>
                <th>Type</th>
                <th>Hop</th>
                <th>Propagated Delay</th>
                <th>Slack</th>
                <th>Importance</th>
                <th>Status</th>
              </tr>
            </thead>
            <tbody>
              {data.nodes.map((n) => (
                <tr key={n.node_id}>
                  <td><strong>{n.entity_id}</strong></td>
                  <td>{n.node_type}</td>
                  <td>{n.hop_distance ?? 0}</td>
                  <td>+{n.propagated_delay_days}d</td>
                  <td>{n.slack_days !== null ? `${n.slack_days}d` : "—"}</td>
                  <td>{n.importance_score.toFixed(3)}</td>
                  <td>
                    {n.is_on_critical_path ? (
                      <Tag colorScheme="2">CRITICAL PATH</Tag>
                    ) : (
                      <Tag colorScheme="8">BUFFER</Tag>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>

      <div className="two-col">
        <Card header={<CardHeader titleText="Eligible Alternative Suppliers" />}>
          <div className="card-body">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Supplier</th>
                  <th>Lead Time</th>
                  <th>Switching Cost</th>
                  <th>MOQ / Cap</th>
                </tr>
              </thead>
              <tbody>
                {data.alternative_suppliers.map((s) => (
                  <tr key={s.supplier_id}>
                    <td>{s.supplier_id}</td>
                    <td>{s.lead_time_days}d</td>
                    <td>${s.switching_cost.toLocaleString()}</td>
                    <td>
                      {s.min_order_quantity} / {s.max_capacity_units}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>

        <Card header={<CardHeader titleText="Warehouse & Substitute Inventory" />}>
          <div className="card-body">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Warehouse</th>
                  <th>Material</th>
                  <th>Unrestricted</th>
                  <th>Substitute?</th>
                </tr>
              </thead>
              <tbody>
                {data.substitute_inventory.map((inv) => (
                  <tr key={`${inv.warehouse_id}-${inv.material_id}`}>
                    <td>{inv.warehouse_id}</td>
                    <td>{inv.material_id}</td>
                    <td>{inv.unrestricted_available}</td>
                    <td>{inv.is_substitute_material ? "Yes" : "No"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
      </div>
    </div>
  );
}

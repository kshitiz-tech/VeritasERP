import { useMemo, useState } from "react";
import { Card, CardHeader, FlexBox, Tag, Title } from "@ui5/webcomponents-react";
import { OperatingModeBadge } from "../components/Badges";
import type { GraphImpactResponse, GraphNodeView } from "../types/veritas";

export function DependencyGraphPage({ data }: { data: GraphImpactResponse }) {
  const [selectedId, setSelectedId] = useState<string>(data.propagation.source_node_id);

  const layout = useMemo(() => {
    const byHop = new Map<number, GraphNodeView[]>();
    for (const node of data.nodes) {
      const hop = node.hop_distance ?? 0;
      const list = byHop.get(hop) ?? [];
      list.push(node);
      byHop.set(hop, list);
    }
    const hops = Array.from(byHop.keys()).sort((a, b) => a - b);
    const coords = new Map<string, { x: number; y: number }>();
    const colWidth = 210;
    const rowHeight = 82;
    let maxRows = 1;
    hops.forEach((hop, colIdx) => {
      const list = byHop.get(hop) ?? [];
      maxRows = Math.max(maxRows, list.length);
      list.forEach((node, rowIdx) => {
        coords.set(node.node_id, {
          x: 110 + colIdx * colWidth,
          y: 65 + rowIdx * rowHeight,
        });
      });
    });
    return {
      coords,
      width: Math.max(760, hops.length * colWidth + 140),
      height: Math.max(320, maxRows * rowHeight + 80),
    };
  }, [data.nodes]);

  const selectedNode = data.nodes.find((n) => n.node_id === selectedId) ?? data.nodes[0];

  return (
    <div className="page-grid">
      <FlexBox alignItems="Center" justifyContent="SpaceBetween" wrap="Wrap">
        <div>
          <Title level="H3">Enterprise Knowledge Graph & Ripple Impact</Title>
          <p className="muted">
            Affected Sales Orders: {data.propagation.affected_sales_orders.join(", ") || "None"} |
            Revenue at Risk: ${data.propagation.total_revenue_at_risk.toLocaleString()}
          </p>
        </div>
        <OperatingModeBadge mode={data.operating_mode} />
      </FlexBox>

      <Card header={<CardHeader titleText="Interactive Causal Impact Subgraph" subtitleText="Click any node to inspect propagated delay, temporal slack, and importance" />}>
        <div className="card-body" style={{ overflowX: "auto" }}>
          <svg width={layout.width} height={layout.height} style={{ background: "#f7f9fc", borderRadius: 8 }}>
            <defs>
              <marker id="arrow" markerWidth="8" markerHeight="8" refX="7" refY="3" orient="auto">
                <path d="M0,0 L0,6 L8,3 z" fill="#5b738b" />
              </marker>
            </defs>
            {data.edges.map((e, i) => {
              const s = layout.coords.get(e.source);
              const t = layout.coords.get(e.target);
              if (!s || !t) return null;
              return (
                <g key={`${e.source}-${e.target}-${i}`}>
                  <line
                    x1={s.x + 68}
                    y1={s.y}
                    x2={t.x - 74}
                    y2={t.y}
                    stroke="#7b91a8"
                    strokeWidth={1.8}
                    markerEnd="url(#arrow)"
                  />
                  <text
                    x={(s.x + t.x) / 2}
                    y={(s.y + t.y) / 2 - 6}
                    fontSize={10}
                    fill="#475569"
                    textAnchor="middle"
                  >
                    {e.edge_type}
                  </text>
                </g>
              );
            })}
            {data.nodes.map((node) => {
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
                  transform={`translate(${pos.x - 68}, ${pos.y - 24})`}
                  style={{ cursor: "pointer" }}
                  onClick={() => setSelectedId(node.node_id)}
                >
                  <rect
                    width={136}
                    height={48}
                    rx={8}
                    fill={fill}
                    stroke={stroke}
                    strokeWidth={isSelected ? 2.5 : 1.5}
                  />
                  <text x={68} y={19} textAnchor="middle" fontSize={11} fontWeight={700} fill="#0f172a">
                    {node.entity_id}
                  </text>
                  <text x={68} y={36} textAnchor="middle" fontSize={10} fill="#475569">
                    {node.node_type} (+{node.propagated_delay_days}d)
                  </text>
                </g>
              );
            })}
          </svg>
        </div>
      </Card>

      {selectedNode && (
        <Card header={<CardHeader titleText={`Inspected Node: ${selectedNode.node_id}`} />}>
          <div className="card-body">
            <FlexBox wrap="Wrap" style={{ gap: "1rem" }}>
              <Tag colorScheme="6">Hop: {selectedNode.hop_distance ?? 0}</Tag>
              <Tag colorScheme="1">Delay: +{selectedNode.propagated_delay_days}d</Tag>
              <Tag colorScheme="7">
                Slack: {selectedNode.slack_days !== null ? `${selectedNode.slack_days}d` : "N/A"}
              </Tag>
              <Tag colorScheme="8">Importance: {selectedNode.importance_score.toFixed(3)}</Tag>
              {selectedNode.is_on_critical_path && <Tag colorScheme="2">CRITICAL PATH</Tag>}
            </FlexBox>
          </div>
        </Card>
      )}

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

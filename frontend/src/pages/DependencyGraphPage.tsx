import { useMemo, useState } from "react";
import {
  Card,
  CardHeader,
  FlexBox,
  MessageStrip,
  ObjectStatus,
  SegmentedButton,
  SegmentedButtonItem,
  Table,
  TableCell,
  TableHeaderCell,
  TableHeaderRow,
  TableRow,
} from "@ui5/webcomponents-react";
import { FioriObjectHeader } from "../components/Badges";
import type { GraphImpactResponse, GraphNodeView } from "../types/veritas";

const EDGE_COLORS: Record<string, string> = {
  SUPPLIES: "#0070f2",
  CONTAINS: "#475569",
  REQUIRES: "#e76500",
  PRODUCES: "#188918",
  FULFILLS: "#7c3aed",
  DELIVERS_TO: "#aa0808",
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
      <FioriObjectHeader
        section="Supply Network Graph"
        title="Enterprise Knowledge Graph & Ripple Propagation"
        subtitle="NetworkX heterogeneous supply graph · BFS/DFS downstream exposure & temporal slack"
        mode={data.operating_mode}
        attributes={[
          { label: "Affected Sales Orders", value: data.propagation.affected_sales_orders.join(", ") || "None" },
          { label: "Revenue at Risk", value: `$${data.propagation.total_revenue_at_risk.toLocaleString()}` },
          { label: "Max Daily Penalty", value: `$${data.propagation.max_daily_penalty_exposure.toLocaleString()}/d` },
          { label: "DAG Cycle Check", value: data.propagation.cycles_detected.length === 0 ? "Acyclic" : `${data.propagation.cycles_detected.length} cycles` },
        ]}
        actions={
          <ObjectStatus
            state={data.propagation.cycles_detected.length === 0 ? "Positive" : "Negative"}
            showDefaultIcon
          >
            {data.propagation.cycles_detected.length === 0 ? "DAG VERIFIED" : "CYCLES DETECTED"}
          </ObjectStatus>
        }
      />

      <Card
        header={
          <CardHeader
            titleText="Supply Network Causal Subgraph"
            subtitleText="Click any SAP entity node to inspect propagated delay, slack, and centrality"
          />
        }
      >
        <div className="card-body">
          <FlexBox alignItems="Center" justifyContent="SpaceBetween" wrap="Wrap" style={{ marginBottom: "0.85rem", gap: "0.5rem" }}>
            <SegmentedButton
              onSelectionChange={(e) => {
                const mode = e.detail.selectedItems[0]?.dataset.mode;
                setCriticalOnly(mode === "critical");
              }}
            >
              <SegmentedButtonItem data-mode="all" selected={!criticalOnly}>
                Full Subgraph ({data.nodes.length})
              </SegmentedButtonItem>
              <SegmentedButtonItem data-mode="critical" selected={criticalOnly}>
                Critical Path ({data.propagation.critical_path_node_ids.length})
              </SegmentedButtonItem>
            </SegmentedButton>

            <FlexBox wrap="Wrap" style={{ gap: "0.55rem" }}>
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
              style={{ background: "#f7f9fb", borderRadius: 10, border: "1px solid #d9e0e6" }}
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
                  fill="#556b82"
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
                  ? "#0070f2"
                  : node.is_on_critical_path
                    ? "#e76500"
                    : "#89919a";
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
                    <text x={76} y={20} textAnchor="middle" fontSize={11.5} fontWeight={700} fill="#1d2d3e">
                      {node.entity_id}
                    </text>
                    <text x={76} y={37} textAnchor="middle" fontSize={10} fill="#556b82">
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
          <strong>Selected Entity {selectedNode.node_id}</strong> — Hop:{" "}
          {selectedNode.hop_distance ?? 0} | Propagated Delay: +{selectedNode.propagated_delay_days}d |
          Temporal Slack:{" "}
          {selectedNode.slack_days !== null ? `${selectedNode.slack_days}d` : "N/A"} |
          Importance Score: {selectedNode.importance_score.toFixed(3)}{" "}
          {selectedNode.is_on_critical_path ? "· ON CRITICAL PATH" : ""}
        </MessageStrip>
      )}

      <Card header={<CardHeader titleText="Critical Path & Downstream Slack Table" />}>
        <div className="card-body">
          <Table
            alternateRowColors
            headerRow={
              <TableHeaderRow sticky>
                <TableHeaderCell>Entity</TableHeaderCell>
                <TableHeaderCell>Node Type</TableHeaderCell>
                <TableHeaderCell>Hop</TableHeaderCell>
                <TableHeaderCell>Propagated Delay</TableHeaderCell>
                <TableHeaderCell>Temporal Slack</TableHeaderCell>
                <TableHeaderCell>Importance</TableHeaderCell>
                <TableHeaderCell>Path Status</TableHeaderCell>
              </TableHeaderRow>
            }
          >
            {data.nodes.map((n) => (
              <TableRow key={n.node_id} navigated={n.node_id === selectedNode?.node_id}>
                <TableCell><strong>{n.entity_id}</strong></TableCell>
                <TableCell>{n.node_type}</TableCell>
                <TableCell>{n.hop_distance ?? 0}</TableCell>
                <TableCell>+{n.propagated_delay_days}d</TableCell>
                <TableCell>{n.slack_days !== null ? `${n.slack_days}d` : "—"}</TableCell>
                <TableCell>{n.importance_score.toFixed(3)}</TableCell>
                <TableCell>
                  <ObjectStatus state={n.is_on_critical_path ? "Critical" : "Positive"} showDefaultIcon>
                    {n.is_on_critical_path ? "CRITICAL PATH" : "BUFFERED"}
                  </ObjectStatus>
                </TableCell>
              </TableRow>
            ))}
          </Table>
        </div>
      </Card>

      <div className="two-col">
        <Card header={<CardHeader titleText="Qualified Alternative Suppliers" />}>
          <div className="card-body">
            <Table
              alternateRowColors
              noDataText="No qualified alternative suppliers found."
              headerRow={
                <TableHeaderRow sticky>
                  <TableHeaderCell>Vendor</TableHeaderCell>
                  <TableHeaderCell>Lead Time</TableHeaderCell>
                  <TableHeaderCell>Switching Cost</TableHeaderCell>
                  <TableHeaderCell>MOQ / Cap</TableHeaderCell>
                </TableHeaderRow>
              }
            >
              {data.alternative_suppliers.map((s) => (
                <TableRow key={s.supplier_id}>
                  <TableCell><strong>{s.supplier_id}</strong></TableCell>
                  <TableCell>{s.lead_time_days}d</TableCell>
                  <TableCell>${s.switching_cost.toLocaleString()}</TableCell>
                  <TableCell>{s.min_order_quantity} / {s.max_capacity_units}</TableCell>
                </TableRow>
              ))}
            </Table>
          </div>
        </Card>

        <Card header={<CardHeader titleText="Plant Stock & Substitute Materials" />}>
          <div className="card-body">
            <Table
              alternateRowColors
              noDataText="No substitute or regional stock available."
              headerRow={
                <TableHeaderRow sticky>
                  <TableHeaderCell>Warehouse</TableHeaderCell>
                  <TableHeaderCell>Material</TableHeaderCell>
                  <TableHeaderCell>Unrestricted</TableHeaderCell>
                  <TableHeaderCell>Substitute?</TableHeaderCell>
                </TableHeaderRow>
              }
            >
              {data.substitute_inventory.map((inv) => (
                <TableRow key={`${inv.warehouse_id}-${inv.material_id}`}>
                  <TableCell><strong>{inv.warehouse_id}</strong></TableCell>
                  <TableCell>{inv.material_id}</TableCell>
                  <TableCell>{inv.unrestricted_available}</TableCell>
                  <TableCell>{inv.is_substitute_material ? "Yes" : "No"}</TableCell>
                </TableRow>
              ))}
            </Table>
          </div>
        </Card>
      </div>
    </div>
  );
}

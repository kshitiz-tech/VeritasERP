import { useState } from "react";
import {
  Button,
  Card,
  CardHeader,
  FlexBox,
  Input,
  Label,
  MessageStrip,
  Option,
  Select,
  Tag,
  TextArea,
  Title,
} from "@ui5/webcomponents-react";
import { veritasApi } from "../api/client";
import { OperatingModeBadge, VerdictBadge } from "../components/Badges";
import type { ERPStateResponse, OverviewResponse } from "../types/veritas";

interface Props {
  data: OverviewResponse;
  erpState: ERPStateResponse;
  onRefresh: () => Promise<void>;
}

type ErpTab = "suppliers" | "inventory" | "orders" | "sandbox";

export function OverviewPage({ data, erpState, onRefresh }: Props) {
  const [scenarioType, setScenarioType] = useState<"prot_001" | "small_v1" | "medium_v1">(
    "prot_001",
  );
  const [seed, setSeed] = useState("42");
  const [replications, setReplications] = useState("100");
  const [epsilon, setEpsilon] = useState("500");
  const [alertText, setAlertText] = useState("");
  const [running, setRunning] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [erpTab, setErpTab] = useState<ErpTab>("suppliers");

  const handleRun = async () => {
    setRunning(true);
    setError(null);
    try {
      await veritasApi.runScenario({
        scenario_type: scenarioType,
        seed: Number(seed) || 42,
        sim_replications: Number(replications) || 100,
        epsilon_regret: Number(epsilon) || 500,
        custom_alert_text: alertText.trim() ? alertText : null,
      });
      await onRefresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to run scenario");
    } finally {
      setRunning(false);
    }
  };

  return (
    <div className="page-grid">
      <div className="page-hero">
        <div>
          <Title level="H3">Enterprise Control Tower — Overview</Title>
          <p className="muted">
            Scenario <strong>{data.scenario_id}</strong> (seed={data.seed}) · Observable state
            strictly isolated from latent simulator truth
          </p>
        </div>
        <FlexBox alignItems="Center" style={{ gap: "0.5rem" }}>
          <OperatingModeBadge mode={data.operating_mode} />
          <VerdictBadge verdict={data.verification_verdict} />
        </FlexBox>
      </div>

      {error && <MessageStrip design="Negative">{error}</MessageStrip>}

      <div className="kpi-grid">
        <Card
          header={
            <CardHeader
              titleText="Selected Optimal Mitigation"
              subtitleText={`Disruption: ${data.active_disruption.id}`}
            />
          }
        >
          <div className="card-body">
            <div className="kpi-value">{data.selected_action_id ?? "NONE"}</div>
            <p className="muted">
              Deterministic Cost:{" "}
              <strong>
                {data.optimal_cost_amount !== null
                  ? `$${data.optimal_cost_amount.toLocaleString()} ${data.optimal_cost_currency}`
                  : "N/A"}
              </strong>
            </p>
          </div>
        </Card>

        <Card
          header={
            <CardHeader
              titleText="Exact Robustness Radius r*(x)"
              subtitleText="Unit-scaled dimensionless margin"
            />
          }
        >
          <div className="card-body">
            <div className="kpi-value ok">
              {data.is_infinite_radius ? "∞" : data.pwa_exact_radius.toFixed(4)}
            </div>
            <p className="muted">Invariant under physical unit rescaling</p>
          </div>
        </Card>

        <Card
          header={
            <CardHeader
              titleText="Disruption Impact Target"
              subtitleText={data.active_disruption.disruption_type}
            />
          }
        >
          <div className="card-body">
            <div className="kpi-value warn">{data.active_disruption.affected_entity_id}</div>
            <p className="muted">
              Delay: +{data.active_disruption.estimated_delay_days.toFixed(1)}d · Severity:{" "}
              {(data.active_disruption.severity * 100).toFixed(0)}%
            </p>
          </div>
        </Card>

        <Card
          header={
            <CardHeader
              titleText="SHA-256 Audit Ledger"
              subtitleText="Append-only governance chain"
            />
          }
        >
          <div className="card-body">
            <div className={`kpi-value ${data.audit_chain_valid ? "ok" : "danger"}`}>
              {data.audit_chain_valid ? "VERIFIED" : "BROKEN"}
            </div>
            <p className="muted">{data.audit_event_count} hash-linked events</p>
          </div>
        </Card>
      </div>

      <Card
        header={
          <CardHeader
            titleText="Scenario & Untrusted Alert Runner"
            subtitleText="Execute deterministic Digital Twin topologies or inject an untrusted supplier alert"
          />
        }
      >
        <div className="card-body form-grid">
          <div>
            <Label>Scenario Topology</Label>
            <Select
              style={{ width: "100%" }}
              onChange={(e) => {
                const val = e.detail.selectedOption?.dataset.value as
                  | "prot_001"
                  | "small_v1"
                  | "medium_v1"
                  | undefined;
                if (val) setScenarioType(val);
              }}
            >
              <Option data-value="prot_001" selected={scenarioType === "prot_001"}>
                PROT-001 (16-Point Acceptance Prototype)
              </Option>
              <Option data-value="small_v1" selected={scenarioType === "small_v1"}>
                small_v1 (Synthetic Digital Twin Small)
              </Option>
              <Option data-value="medium_v1" selected={scenarioType === "medium_v1"}>
                medium_v1 (Synthetic Digital Twin Medium)
              </Option>
            </Select>
          </div>

          <div>
            <Label>Deterministic Seed</Label>
            <Input value={seed} onInput={(e) => setSeed(e.target.value)} style={{ width: "100%" }} />
          </div>

          <div>
            <Label>SimPy CRN Replications</Label>
            <Input
              value={replications}
              onInput={(e) => setReplications(e.target.value)}
              style={{ width: "100%" }}
            />
          </div>

          <div>
            <Label>Materiality ε-Regret ($)</Label>
            <Input
              value={epsilon}
              onInput={(e) => setEpsilon(e.target.value)}
              style={{ width: "100%" }}
            />
          </div>

          <div style={{ gridColumn: "1 / -1" }}>
            <Label>Optional Untrusted Supplier Alert Text (Isolated inside &lt;untrusted_data&gt;)</Label>
            <TextArea
              rows={2}
              value={alertText}
              placeholder="e.g. Customs hold on PO-4500001 delaying delivery by 9 days (leave empty for default disruption)"
              onInput={(e) => setAlertText(e.target.value)}
              style={{ width: "100%" }}
            />
          </div>

          <div>
            <Button design="Emphasized" disabled={running} onClick={handleRun}>
              {running ? "Executing 8-Role Pipeline..." : "Run Deterministic Pipeline"}
            </Button>
          </div>
        </div>
      </Card>

      <Card
        header={
          <CardHeader
            titleText="Observable ERP Master, Uncertainty & SAP Sandbox Contract Explorer"
            subtitleText={`Active Mode: ${erpState.operating_mode} · Zero silent fallback between SAP Sandbox and Digital Twin`}
          />
        }
      >
        <div className="card-body">
          <div className="tab-strip">
            <button
              type="button"
              className={`tab-btn ${erpTab === "suppliers" ? "active" : ""}`}
              onClick={() => setErpTab("suppliers")}
            >
              Suppliers ({erpState.suppliers.length})
            </button>
            <button
              type="button"
              className={`tab-btn ${erpTab === "inventory" ? "active" : ""}`}
              onClick={() => setErpTab("inventory")}
            >
              Inventory & Noise ({erpState.inventory_records.length})
            </button>
            <button
              type="button"
              className={`tab-btn ${erpTab === "orders" ? "active" : ""}`}
              onClick={() => setErpTab("orders")}
            >
              PO / Production / Sales Orders ({erpState.purchase_orders.length} /{" "}
              {erpState.production_orders.length} / {erpState.sales_orders.length})
            </button>
            <button
              type="button"
              className={`tab-btn ${erpTab === "sandbox" ? "active" : ""}`}
              onClick={() => setErpTab("sandbox")}
            >
              SAP S/4HANA Sandbox Contracts ({erpState.sap_sandbox_recorded_suppliers.length + erpState.sap_sandbox_recorded_orders.length})
            </button>
          </div>

          {erpTab === "suppliers" && (
            <div style={{ overflowX: "auto" }}>
              <table className="data-table">
                <thead>
                  <tr>
                    <th>ID</th>
                    <th>Name</th>
                    <th>Country</th>
                    <th>Lead Time (d)</th>
                    <th>Reliability</th>
                    <th>Switching Cost</th>
                    <th>MOQ / Max Cap</th>
                    <th>Provenance</th>
                  </tr>
                </thead>
                <tbody>
                  {erpState.suppliers.map((s) => (
                    <tr key={s.id}>
                      <td><strong>{s.id}</strong></td>
                      <td>{s.name}</td>
                      <td>{s.country}</td>
                      <td>{s.base_lead_time_days} ± {s.lead_time_std_days}</td>
                      <td>{(s.reliability_score * 100).toFixed(1)}%</td>
                      <td>${s.switching_cost.amount.toLocaleString()}</td>
                      <td>{s.min_order_quantity} / {s.max_capacity_units}</td>
                      <td><Tag colorScheme="7">{s.provenance.source_type}</Tag></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}

          {erpTab === "inventory" && (
            <div style={{ overflowX: "auto" }}>
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Record ID</th>
                    <th>Material</th>
                    <th>Warehouse</th>
                    <th>On Hand</th>
                    <th>Reserved</th>
                    <th>Observed 95% Interval</th>
                    <th>Completeness</th>
                    <th>Imputed?</th>
                  </tr>
                </thead>
                <tbody>
                  {erpState.inventory_records.map((inv) => (
                    <tr key={inv.id}>
                      <td><strong>{inv.id}</strong></td>
                      <td>{inv.material_id}</td>
                      <td>{inv.warehouse_id}</td>
                      <td>{inv.quantity_on_hand.value} {inv.quantity_on_hand.unit}</td>
                      <td>{inv.reserved_quantity.value} {inv.reserved_quantity.unit}</td>
                      <td>
                        {inv.uncertainty.lower_95 !== null && inv.uncertainty.lower_95 !== undefined
                          ? `[${inv.uncertainty.lower_95}, ${inv.uncertainty.upper_95}]`
                          : "Exact / Unbanded"}
                      </td>
                      <td>{(inv.uncertainty.completeness_score * 100).toFixed(0)}%</td>
                      <td>
                        <Tag colorScheme={inv.uncertainty.is_imputed ? "2" : "8"}>
                          {inv.uncertainty.is_imputed ? "IMPUTED" : "OBSERVED"}
                        </Tag>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}

          {erpTab === "orders" && (
            <div className="two-col">
              <div>
                <Label>Purchase Orders</Label>
                <table className="data-table">
                  <thead>
                    <tr>
                      <th>PO ID</th>
                      <th>Supplier</th>
                      <th>Material</th>
                      <th>Qty</th>
                      <th>Unit Price</th>
                    </tr>
                  </thead>
                  <tbody>
                    {erpState.purchase_orders.map((po) => (
                      <tr key={po.id}>
                        <td><strong>{po.id}</strong></td>
                        <td>{po.supplier_id}</td>
                        <td>{po.items[0]?.material_id}</td>
                        <td>{po.items[0]?.quantity.value}</td>
                        <td>${po.items[0]?.unit_price.amount}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <div>
                <Label>Downstream Sales Orders</Label>
                <table className="data-table">
                  <thead>
                    <tr>
                      <th>SO ID</th>
                      <th>Customer</th>
                      <th>Qty</th>
                      <th>Unit Rev</th>
                      <th>Late Penalty/d</th>
                    </tr>
                  </thead>
                  <tbody>
                    {erpState.sales_orders.map((so) => (
                      <tr key={so.id}>
                        <td><strong>{so.id}</strong></td>
                        <td>{so.customer_id}</td>
                        <td>{so.ordered_quantity.value}</td>
                        <td>${so.unit_revenue.amount}</td>
                        <td>${so.late_penalty_per_day.amount}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}

          {erpTab === "sandbox" && (
            <div className="stack-sm">
              <MessageStrip design="Information" hideCloseButton>
                {erpState.sap_sandbox_notice}
              </MessageStrip>
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Entity Type</th>
                    <th>ID</th>
                    <th>Summary</th>
                    <th>Endpoint</th>
                    <th>Provenance</th>
                  </tr>
                </thead>
                <tbody>
                  {erpState.sap_sandbox_recorded_suppliers.map((s) => (
                    <tr key={s.id}>
                      <td>BusinessPartner</td>
                      <td><strong>{s.id}</strong></td>
                      <td>{s.name} ({s.country})</td>
                      <td className="mono">{s.provenance.endpoint}</td>
                      <td><Tag colorScheme="6">{s.provenance.source_type}</Tag></td>
                    </tr>
                  ))}
                  {erpState.sap_sandbox_recorded_materials.map((m) => (
                    <tr key={m.id}>
                      <td>Product</td>
                      <td><strong>{m.id}</strong></td>
                      <td>{m.name} ({m.base_unit})</td>
                      <td className="mono">{m.provenance.endpoint}</td>
                      <td><Tag colorScheme="6">{m.provenance.source_type}</Tag></td>
                    </tr>
                  ))}
                  {erpState.sap_sandbox_recorded_orders.map((po) => (
                    <tr key={po.id}>
                      <td>PurchaseOrder</td>
                      <td><strong>{po.id}</strong></td>
                      <td>Supplier {po.supplier_id} · {po.items[0]?.quantity.value} {po.items[0]?.material_id}</td>
                      <td className="mono">{po.provenance.endpoint}</td>
                      <td><Tag colorScheme="6">{po.provenance.source_type}</Tag></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      </Card>
    </div>
  );
}

import { useState } from "react";
import {
  AnalyticalCardHeader,
  Button,
  Card,
  CardHeader,
  Input,
  Label,
  MessageStrip,
  NumericSideIndicator,
  ObjectStatus,
  Option,
  Select,
  Tab,
  TabContainer,
  Table,
  TableCell,
  TableHeaderCell,
  TableHeaderRow,
  TableRow,
  TextArea,
  ValueColor,
} from "@ui5/webcomponents-react";
import { veritasApi } from "../api/client";
import { FioriObjectHeader } from "../components/Badges";
import type { ERPStateResponse, OverviewResponse } from "../types/veritas";

interface Props {
  data: OverviewResponse;
  erpState: ERPStateResponse;
  onRefresh: () => Promise<void>;
}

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
      <FioriObjectHeader
        section="Control Tower Overview"
        title={`Supply Chain Disruption Control Tower · ${data.scenario_id}`}
        subtitle="SAP S/4HANA Fiori Overview · Deterministic optimization with strict observable-state isolation"
        mode={data.operating_mode}
        verdict={data.verification_verdict}
        attributes={[
          { label: "Scenario Seed", value: String(data.seed) },
          { label: "Active Disruption", value: data.active_disruption.id },
          { label: "Target Object", value: data.active_disruption.affected_entity_id },
          {
            label: "Suppliers / Materials / POs",
            value: `${data.entity_counts.suppliers ?? 0} / ${data.entity_counts.materials ?? 0} / ${data.entity_counts.purchase_orders ?? 0}`,
          },
          {
            label: "Sales Orders",
            value: String(data.entity_counts.sales_orders ?? 0),
          },
        ]}
      />

      {error && <MessageStrip design="Negative">{error}</MessageStrip>}

      <div className="kpi-grid">
        <Card
          header={
            <AnalyticalCardHeader
              titleText="Selected Optimal Mitigation"
              subtitleText={data.active_disruption.id}
              value={data.optimal_cost_amount !== null ? data.optimal_cost_amount.toLocaleString() : "N/A"}
              scale={data.optimal_cost_currency}
              state="Good"
              unitOfMeasurement={data.selected_action_id ?? "NONE"}
              description={`Action: ${data.selected_action_id ?? "None"}`}
            >
              <NumericSideIndicator
                titleText="Verdict"
                number={data.verification_verdict === "PROCEED_LOW_RISK" ? "SAFE" : "REVIEW"}
                state={
                  data.verification_verdict === "PROCEED_LOW_RISK"
                    ? ValueColor.Good
                    : ValueColor.Critical
                }
              />
            </AnalyticalCardHeader>
          }
        />

        <Card
          header={
            <AnalyticalCardHeader
              titleText="Exact Robustness Radius r*(x)"
              subtitleText="Unit-Scaled PWA Certificate"
              value={data.is_infinite_radius ? "∞" : data.pwa_exact_radius.toFixed(3)}
              state="Good"
              unitOfMeasurement="σ units"
              description="Dimensionless margin; invariant under days → hours"
            />
          }
        />

        <Card
          header={
            <AnalyticalCardHeader
              titleText="Disruption Severity & Delay"
              subtitleText={data.active_disruption.disruption_type}
              value={`+${data.active_disruption.estimated_delay_days.toFixed(1)}`}
              scale="days"
              state="Critical"
              trend="Up"
              unitOfMeasurement={data.active_disruption.affected_entity_id}
              description={`Reported Severity: ${(data.active_disruption.severity * 100).toFixed(0)}%`}
            />
          }
        />

        <Card
          header={
            <AnalyticalCardHeader
              titleText="SHA-256 Governance Ledger"
              subtitleText="Tamper-Evident Audit Chain"
              value={String(data.audit_event_count)}
              scale="events"
              state={data.audit_chain_valid ? "Good" : "Error"}
              description={data.audit_chain_valid ? "Hash chain cryptographically verified" : "Chain tampered!"}
            />
          }
        />
      </div>

      <Card
        header={
          <CardHeader
            titleText="Scenario Execution & Untrusted Supplier Alert Parameters"
            subtitleText="Configure Digital Twin seed, CRN rollouts, or test external alert ingestion"
          />
        }
      >
        <div className="card-body form-grid">
          <div>
            <Label showColon>Scenario Topology</Label>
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
            <Label showColon>Deterministic Seed</Label>
            <Input value={seed} onInput={(e) => setSeed(e.target.value)} style={{ width: "100%" }} />
          </div>

          <div>
            <Label showColon>SimPy CRN Replications</Label>
            <Input
              value={replications}
              onInput={(e) => setReplications(e.target.value)}
              style={{ width: "100%" }}
            />
          </div>

          <div>
            <Label showColon>Materiality ε-Regret ($)</Label>
            <Input
              value={epsilon}
              onInput={(e) => setEpsilon(e.target.value)}
              style={{ width: "100%" }}
            />
          </div>

          <div style={{ gridColumn: "1 / -1" }}>
            <Label showColon>Optional External Alert Text (Sanitized inside &lt;untrusted_data&gt;)</Label>
            <TextArea
              rows={2}
              value={alertText}
              placeholder="e.g. Customs hold on PO-4500001 delaying delivery by 9 days (leave blank for default disruption)"
              onInput={(e) => setAlertText(e.target.value)}
              style={{ width: "100%" }}
            />
          </div>

          <div>
            <Button design="Emphasized" icon="play" disabled={running} onClick={handleRun}>
              {running ? "Executing 8-Role Pipeline..." : "Execute Pipeline"}
            </Button>
          </div>
        </div>
      </Card>

      <Card
        header={
          <CardHeader
            titleText="Observable ERP Master Data & SAP S/4HANA Sandbox Contracts"
            subtitleText="Strict provenance separation between Synthetic Digital Twin and SAP Sandbox OData V2/V4 fixtures"
          />
        }
      >
        <div className="card-body">
          <TabContainer>
            <Tab text={`Business Partners (${erpState.suppliers.length})`} icon="supplier" selected>
              <Table
                alternateRowColors
                headerRow={
                  <TableHeaderRow sticky>
                    <TableHeaderCell>Vendor ID</TableHeaderCell>
                    <TableHeaderCell>Name</TableHeaderCell>
                    <TableHeaderCell>Country</TableHeaderCell>
                    <TableHeaderCell>Lead Time</TableHeaderCell>
                    <TableHeaderCell>Reliability</TableHeaderCell>
                    <TableHeaderCell>Switching Cost</TableHeaderCell>
                    <TableHeaderCell>MOQ / Max Cap</TableHeaderCell>
                    <TableHeaderCell>Source</TableHeaderCell>
                  </TableHeaderRow>
                }
              >
                {erpState.suppliers.map((s) => (
                  <TableRow key={s.id}>
                    <TableCell><strong>{s.id}</strong></TableCell>
                    <TableCell>{s.name}</TableCell>
                    <TableCell>{s.country}</TableCell>
                    <TableCell>{s.base_lead_time_days} ± {s.lead_time_std_days} d</TableCell>
                    <TableCell>{(s.reliability_score * 100).toFixed(1)}%</TableCell>
                    <TableCell>${s.switching_cost.amount.toLocaleString()}</TableCell>
                    <TableCell>{s.min_order_quantity} / {s.max_capacity_units}</TableCell>
                    <TableCell>
                      <ObjectStatus state="Information">{s.provenance.source_type}</ObjectStatus>
                    </TableCell>
                  </TableRow>
                ))}
              </Table>
            </Tab>

            <Tab text={`Inventory & Noise (${erpState.inventory_records.length})`} icon="inventory">
              <Table
                alternateRowColors
                headerRow={
                  <TableHeaderRow sticky>
                    <TableHeaderCell>Record ID</TableHeaderCell>
                    <TableHeaderCell>Material</TableHeaderCell>
                    <TableHeaderCell>Plant / WH</TableHeaderCell>
                    <TableHeaderCell>Unrestricted</TableHeaderCell>
                    <TableHeaderCell>Reserved</TableHeaderCell>
                    <TableHeaderCell>95% Noise Band</TableHeaderCell>
                    <TableHeaderCell>Completeness</TableHeaderCell>
                    <TableHeaderCell>Status</TableHeaderCell>
                  </TableHeaderRow>
                }
              >
                {erpState.inventory_records.map((inv) => (
                  <TableRow key={inv.id}>
                    <TableCell><strong>{inv.id}</strong></TableCell>
                    <TableCell>{inv.material_id}</TableCell>
                    <TableCell>{inv.warehouse_id}</TableCell>
                    <TableCell>{inv.quantity_on_hand.value} {inv.quantity_on_hand.unit}</TableCell>
                    <TableCell>{inv.reserved_quantity.value} {inv.reserved_quantity.unit}</TableCell>
                    <TableCell>
                      {inv.uncertainty.lower_95 !== null && inv.uncertainty.lower_95 !== undefined
                        ? `[${inv.uncertainty.lower_95}, ${inv.uncertainty.upper_95}]`
                        : "Exact"}
                    </TableCell>
                    <TableCell>{(inv.uncertainty.completeness_score * 100).toFixed(0)}%</TableCell>
                    <TableCell>
                      <ObjectStatus state={inv.uncertainty.is_imputed ? "Critical" : "Positive"} showDefaultIcon>
                        {inv.uncertainty.is_imputed ? "IMPUTED" : "OBSERVED"}
                      </ObjectStatus>
                    </TableCell>
                  </TableRow>
                ))}
              </Table>
            </Tab>

            <Tab text={`PO & Sales Orders (${erpState.purchase_orders.length + erpState.sales_orders.length})`} icon="customer-order-entry">
              <div className="two-col">
                <Table
                  alternateRowColors
                  headerRow={
                    <TableHeaderRow sticky>
                      <TableHeaderCell>Purchasing Doc</TableHeaderCell>
                      <TableHeaderCell>Vendor</TableHeaderCell>
                      <TableHeaderCell>Material</TableHeaderCell>
                      <TableHeaderCell>Qty</TableHeaderCell>
                      <TableHeaderCell>Net Price</TableHeaderCell>
                    </TableHeaderRow>
                  }
                >
                  {erpState.purchase_orders.map((po) => (
                    <TableRow key={po.id}>
                      <TableCell><strong>{po.id}</strong></TableCell>
                      <TableCell>{po.supplier_id}</TableCell>
                      <TableCell>{po.items[0]?.material_id}</TableCell>
                      <TableCell>{po.items[0]?.quantity.value}</TableCell>
                      <TableCell>${po.items[0]?.unit_price.amount}</TableCell>
                    </TableRow>
                  ))}
                </Table>

                <Table
                  alternateRowColors
                  headerRow={
                    <TableHeaderRow sticky>
                      <TableHeaderCell>Sales Order</TableHeaderCell>
                      <TableHeaderCell>Customer</TableHeaderCell>
                      <TableHeaderCell>Qty</TableHeaderCell>
                      <TableHeaderCell>Unit Rev</TableHeaderCell>
                      <TableHeaderCell>Late Penalty/d</TableHeaderCell>
                    </TableHeaderRow>
                  }
                >
                  {erpState.sales_orders.map((so) => (
                    <TableRow key={so.id}>
                      <TableCell><strong>{so.id}</strong></TableCell>
                      <TableCell>{so.customer_id}</TableCell>
                      <TableCell>{so.ordered_quantity.value}</TableCell>
                      <TableCell>${so.unit_revenue.amount}</TableCell>
                      <TableCell>${so.late_penalty_per_day.amount}</TableCell>
                    </TableRow>
                  ))}
                </Table>
              </div>
            </Tab>

            <Tab
              text={`SAP S/4HANA Sandbox (${erpState.sap_sandbox_recorded_suppliers.length + erpState.sap_sandbox_recorded_orders.length})`}
              icon="chain-link"
            >
              <div className="stack-sm">
                <MessageStrip design="Information" hideCloseButton>
                  {erpState.sap_sandbox_notice}
                </MessageStrip>
                <Table
                  alternateRowColors
                  headerRow={
                    <TableHeaderRow sticky>
                      <TableHeaderCell>OData Entity</TableHeaderCell>
                      <TableHeaderCell>ID</TableHeaderCell>
                      <TableHeaderCell>Description</TableHeaderCell>
                      <TableHeaderCell>SAP OData Endpoint</TableHeaderCell>
                      <TableHeaderCell>Provenance</TableHeaderCell>
                    </TableHeaderRow>
                  }
                >
                  {erpState.sap_sandbox_recorded_suppliers.map((s) => (
                    <TableRow key={s.id}>
                      <TableCell>A_BusinessPartner</TableCell>
                      <TableCell><strong>{s.id}</strong></TableCell>
                      <TableCell>{s.name} ({s.country})</TableCell>
                      <TableCell><span className="mono">{s.provenance.endpoint}</span></TableCell>
                      <TableCell>
                        <ObjectStatus state="Information" showDefaultIcon>
                          {s.provenance.source_type}
                        </ObjectStatus>
                      </TableCell>
                    </TableRow>
                  ))}
                  {erpState.sap_sandbox_recorded_materials.map((m) => (
                    <TableRow key={m.id}>
                      <TableCell>A_Product</TableCell>
                      <TableCell><strong>{m.id}</strong></TableCell>
                      <TableCell>{m.name} ({m.base_unit})</TableCell>
                      <TableCell><span className="mono">{m.provenance.endpoint}</span></TableCell>
                      <TableCell>
                        <ObjectStatus state="Information" showDefaultIcon>
                          {m.provenance.source_type}
                        </ObjectStatus>
                      </TableCell>
                    </TableRow>
                  ))}
                  {erpState.sap_sandbox_recorded_orders.map((po) => (
                    <TableRow key={po.id}>
                      <TableCell>A_PurchaseOrder</TableCell>
                      <TableCell><strong>{po.id}</strong></TableCell>
                      <TableCell>
                        Vendor {po.supplier_id} · {po.items[0]?.quantity.value} {po.items[0]?.material_id}
                      </TableCell>
                      <TableCell><span className="mono">{po.provenance.endpoint}</span></TableCell>
                      <TableCell>
                        <ObjectStatus state="Information" showDefaultIcon>
                          {po.provenance.source_type}
                        </ObjectStatus>
                      </TableCell>
                    </TableRow>
                  ))}
                </Table>
              </div>
            </Tab>
          </TabContainer>
        </div>
      </Card>
    </div>
  );
}

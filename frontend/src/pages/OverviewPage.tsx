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
  TextArea,
  Title,
} from "@ui5/webcomponents-react";
import { veritasApi } from "../api/client";
import { OperatingModeBadge, VerdictBadge } from "../components/Badges";
import type { OverviewResponse } from "../types/veritas";

interface Props {
  data: OverviewResponse;
  onRefresh: () => Promise<void>;
}

export function OverviewPage({ data, onRefresh }: Props) {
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
      <FlexBox alignItems="Center" justifyContent="SpaceBetween" wrap="Wrap" style={{ gap: "1rem" }}>
        <div>
          <Title level="H3">Enterprise Overview</Title>
          <p className="muted">
            Scenario <strong>{data.scenario_id}</strong> (seed={data.seed}) — Deterministic core +
            strict observable-state isolation
          </p>
        </div>
        <FlexBox alignItems="Center" style={{ gap: "0.5rem" }}>
          <OperatingModeBadge mode={data.operating_mode} />
          <VerdictBadge verdict={data.verification_verdict} />
        </FlexBox>
      </FlexBox>

      {error && <MessageStrip design="Negative">{error}</MessageStrip>}

      <div className="kpi-grid">
        <Card header={<CardHeader titleText="Selected Mitigation" subtitleText={data.active_disruption.id} />}>
          <div className="card-body">
            <div className="kpi-value">{data.selected_action_id ?? "NONE"}</div>
            <p className="muted">
              Cost:{" "}
              {data.optimal_cost_amount !== null
                ? `$${data.optimal_cost_amount.toLocaleString()} ${data.optimal_cost_currency}`
                : "N/A"}
            </p>
          </div>
        </Card>

        <Card header={<CardHeader titleText="Exact Robustness Radius" subtitleText="Standardized PWA r*(x)" />}>
          <div className="card-body">
            <div className="kpi-value">
              {data.is_infinite_radius ? "∞" : data.pwa_exact_radius.toFixed(4)}
            </div>
            <p className="muted">Unit-consistent dimensionless margin</p>
          </div>
        </Card>

        <Card header={<CardHeader titleText="Disruption Impacted Entity" subtitleText={data.active_disruption.disruption_type} />}>
          <div className="card-body">
            <div className="kpi-value">{data.active_disruption.affected_entity_id}</div>
            <p className="muted">
              Delay: +{data.active_disruption.estimated_delay_days.toFixed(1)}d | Severity:{" "}
              {(data.active_disruption.severity * 100).toFixed(0)}%
            </p>
          </div>
        </Card>

        <Card header={<CardHeader titleText="Tamper-Evident Audit Chain" subtitleText="SHA-256 Hash Linked" />}>
          <div className="card-body">
            <div className="kpi-value">{data.audit_chain_valid ? "VERIFIED" : "BROKEN"}</div>
            <p className="muted">{data.audit_event_count} immutable events recorded</p>
          </div>
        </Card>
      </div>

      <Card header={<CardHeader titleText="Scenario & Untrusted Alert Runner" subtitleText="Run reproducible Digital Twin workflows or test untrusted alert ingestion" />}>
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
                PROT-001 (Single-Component Procurement Disruption)
              </Option>
              <Option data-value="small_v1" selected={scenarioType === "small_v1"}>
                small_v1 (Synthetic Twin Small)
              </Option>
              <Option data-value="medium_v1" selected={scenarioType === "medium_v1"}>
                medium_v1 (Synthetic Twin Medium)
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
            <Label>Regret Threshold ε ($)</Label>
            <Input
              value={epsilon}
              onInput={(e) => setEpsilon(e.target.value)}
              style={{ width: "100%" }}
            />
          </div>

          <div style={{ gridColumn: "1 / -1" }}>
            <Label>Optional Untrusted Supplier Alert Text (Prompt-Injection Isolated)</Label>
            <TextArea
              rows={2}
              value={alertText}
              placeholder="e.g. Carrier delay on PO-4500001 by 9 days (optional; leave blank for default scenario disruption)"
              onInput={(e) => setAlertText(e.target.value)}
              style={{ width: "100%" }}
            />
          </div>

          <div>
            <Button design="Emphasized" disabled={running} onClick={handleRun}>
              {running ? "Running 8-Role Pipeline..." : "Run Deterministic Pipeline"}
            </Button>
          </div>
        </div>
      </Card>

      <div className="two-col">
        <Card header={<CardHeader titleText="Observable ERP Master Counts" subtitleText={data.provider_capabilities.notes} />}>
          <div className="card-body">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Entity Type</th>
                  <th>Count</th>
                </tr>
              </thead>
              <tbody>
                {Object.entries(data.entity_counts).map(([k, v]) => (
                  <tr key={k}>
                    <td>{k}</td>
                    <td>{v}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>

        <Card header={<CardHeader titleText="Offline BPI 2019 Process Mining Baseline" subtitleText="ADR-0003 Isolated JSON Artifact" />}>
          <div className="card-body">
            {data.process_mining_summary ? (
              <div className="stack-sm">
                <p>
                  <strong>Dataset:</strong> {data.process_mining_summary.dataset_name} (
                  {data.process_mining_summary.mining_engine})
                </p>
                <p>
                  <strong>Cases / Events:</strong> {data.process_mining_summary.total_cases} /{" "}
                  {data.process_mining_summary.total_events}
                </p>
                <p>
                  <strong>Conformance Fitness:</strong>{" "}
                  {(data.process_mining_summary.conformance_fitness * 100).toFixed(1)}%
                </p>
                <p>
                  <strong>Mean / P95 Case Duration:</strong>{" "}
                  {data.process_mining_summary.mean_case_duration_days}d /{" "}
                  {data.process_mining_summary.p95_case_duration_days}d
                </p>
                {data.process_mining_summary.bottleneck_edge && (
                  <p>
                    <strong>Top Bottleneck:</strong>{" "}
                    {data.process_mining_summary.bottleneck_edge.source_activity} →{" "}
                    {data.process_mining_summary.bottleneck_edge.target_activity} (
                    {data.process_mining_summary.bottleneck_edge.p95_duration_days}d p95)
                  </p>
                )}
              </div>
            ) : (
              <p className="muted">No process mining summary loaded.</p>
            )}
          </div>
        </Card>
      </div>
    </div>
  );
}

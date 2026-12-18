import { Card, CardHeader, FlexBox, MessageStrip, Tag, Title } from "@ui5/webcomponents-react";
import { OperatingModeBadge } from "../components/Badges";
import type { BenchmarksResponse } from "../types/veritas";

export function BenchmarksPage({ data }: { data: BenchmarksResponse }) {
  const pm = data.process_mining_summary;
  const tel = data.latest_run_telemetry;
  return (
    <div className="page-grid">
      <div className="page-hero">
        <div>
          <Title level="H3">Research Benchmark & Process-Mining Telemetry</Title>
          <p className="muted">
            Zero fabricated metrics: only verified tool outputs and ADR-0003 isolated offline JSON
            artifacts
          </p>
        </div>
        <OperatingModeBadge mode={data.operating_mode} />
      </div>

      <MessageStrip design="Information" hideCloseButton>
        <Tag colorScheme="1">{data.phase7_benchmark_suite_status}</Tag> {data.notice}
      </MessageStrip>

      <div className="kpi-grid">
        <Card header={<CardHeader titleText="MILP Solve Latency" subtitleText={`${tel.scenario_id} (seed=${tel.seed})`} />}>
          <div className="card-body">
            <div className="kpi-value">{(tel.milp_solve_time_seconds * 1000).toFixed(2)} ms</div>
            <p className="muted">Optimality Gap: {tel.optimality_gap ?? "N/A"}</p>
          </div>
        </Card>

        <Card header={<CardHeader titleText="SimPy CRN Rollouts" subtitleText="Monte Carlo uncertainty" />}>
          <div className="card-body">
            <div className="kpi-value">{tel.sim_replications}</div>
            <p className="muted">CRN Pairing: {tel.crn_enabled ? "Enabled" : "Disabled"}</p>
          </div>
        </Card>

        <Card header={<CardHeader titleText="BPI 2019 Conformance Fitness" subtitleText={pm ? pm.mining_engine : "N/A"} />}>
          <div className="card-body">
            <div className="kpi-value ok">
              {pm ? `${(pm.conformance_fitness * 100).toFixed(1)}%` : "—"}
            </div>
            <p className="muted">
              {pm ? `Deviation Rate: ${(pm.deviation_rate * 100).toFixed(1)}%` : "Unavailable"}
            </p>
          </div>
        </Card>

        <Card header={<CardHeader titleText="P95 Case Duration" subtitleText="BPI 2019 Purchase-to-Pay" />}>
          <div className="card-body">
            <div className="kpi-value warn">
              {pm ? `${pm.p95_case_duration_days} d` : "—"}
            </div>
            <p className="muted">
              {pm ? `Mean: ${pm.mean_case_duration_days}d (${pm.total_cases} cases)` : ""}
            </p>
          </div>
        </Card>
      </div>

      {pm && (
        <div className="two-col">
          <Card header={<CardHeader titleText="Directly-Follows Graph (DFG) Bottlenecks" subtitleText="Sorted by P95 transition duration (days)" />}>
            <div className="card-body">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Transition</th>
                    <th>Freq</th>
                    <th>Mean (d)</th>
                    <th>P95 (d)</th>
                  </tr>
                </thead>
                <tbody>
                  {pm.dfg_edges.map((e) => {
                    const isBottleneck =
                      pm.bottleneck_edge?.source_activity === e.source_activity &&
                      pm.bottleneck_edge?.target_activity === e.target_activity;
                    return (
                      <tr key={`${e.source_activity}->${e.target_activity}`}>
                        <td>
                          {e.source_activity} → {e.target_activity}{" "}
                          {isBottleneck && <Tag colorScheme="2">BOTTLENECK</Tag>}
                        </td>
                        <td>{e.frequency}</td>
                        <td>{e.mean_duration_days}</td>
                        <td><strong>{e.p95_duration_days}</strong></td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </Card>

          <Card header={<CardHeader titleText="Observed P2P Process Variants" subtitleText="Isolated JSON summary from offline pm4py pipeline" />}>
            <div className="card-body stack-md">
              {pm.top_variants.map((v, i) => (
                <div key={i} className="stack-sm">
                  <FlexBox justifyContent="SpaceBetween">
                    <strong>
                      Variant {i + 1} ({v.case_count} cases)
                    </strong>
                    <span className="mono">{(v.fraction * 100).toFixed(1)}%</span>
                  </FlexBox>
                  <div className="bar-track">
                    <div
                      className="bar-seg"
                      style={{ width: `${v.fraction * 100}%`, backgroundColor: "#0a6ed1" }}
                    />
                  </div>
                  <div className="muted">{v.activities.join(" → ")}</div>
                </div>
              ))}
            </div>
          </Card>
        </div>
      )}
    </div>
  );
}

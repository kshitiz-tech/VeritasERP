import { Card, CardHeader, FlexBox, MessageStrip, Tag, Title } from "@ui5/webcomponents-react";
import { OperatingModeBadge } from "../components/Badges";
import type { BenchmarksResponse } from "../types/veritas";

export function BenchmarksPage({ data }: { data: BenchmarksResponse }) {
  const pm = data.process_mining_summary;
  const tel = data.latest_run_telemetry;
  return (
    <div className="page-grid">
      <FlexBox alignItems="Center" justifyContent="SpaceBetween" wrap="Wrap">
        <div>
          <Title level="H3">Research Benchmark & Process-Mining Telemetry</Title>
          <p className="muted">
            Strict non-fabrication policy: only verified tool outputs and offline JSON artifacts
          </p>
        </div>
        <OperatingModeBadge mode={data.operating_mode} />
      </FlexBox>

      <MessageStrip design="Information" hideCloseButton>
        <Tag colorScheme="1">{data.phase7_benchmark_suite_status}</Tag> {data.notice}
      </MessageStrip>

      <div className="two-col">
        <Card header={<CardHeader titleText="Measured Scenario Telemetry" subtitleText={`${tel.scenario_id} (seed=${tel.seed})`} />}>
          <div className="card-body stack-sm">
            <p>
              <strong>MILP Solve Time:</strong> {(tel.milp_solve_time_seconds * 1000).toFixed(2)} ms
            </p>
            <p>
              <strong>Oracle Solve Time:</strong>{" "}
              {tel.oracle_solve_time_seconds !== null
                ? `${(tel.oracle_solve_time_seconds * 1000).toFixed(2)} ms`
                : "N/A"}
            </p>
            <p>
              <strong>Optimality Gap:</strong>{" "}
              {tel.optimality_gap !== null ? tel.optimality_gap : "N/A"}
            </p>
            <p>
              <strong>SimPy CRN Replications:</strong> {tel.sim_replications} (CRN:{" "}
              {tel.crn_enabled ? "Enabled" : "Disabled"})
            </p>
            <p>
              <strong>PWA Exact Radius / ε-Radius:</strong> {tel.pwa_exact_radius.toFixed(4)} /{" "}
              {tel.epsilon_regret_radius !== null ? tel.epsilon_regret_radius.toFixed(4) : "—"}
            </p>
          </div>
        </Card>

        <Card header={<CardHeader titleText="BPI Challenge 2019 DFG Bottlenecks" subtitleText={pm ? `Engine: ${pm.mining_engine}` : "Unavailable"} />}>
          <div className="card-body">
            {pm ? (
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
                  {pm.dfg_edges.slice(0, 6).map((e) => (
                    <tr key={`${e.source_activity}->${e.target_activity}`}>
                      <td>
                        {e.source_activity} → {e.target_activity}
                      </td>
                      <td>{e.frequency}</td>
                      <td>{e.mean_duration_days}</td>
                      <td>{e.p95_duration_days}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            ) : (
              <p className="muted">Run `make process-mining` to generate offline DFG summary JSON.</p>
            )}
          </div>
        </Card>
      </div>
    </div>
  );
}

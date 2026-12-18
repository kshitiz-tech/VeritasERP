import {
  AnalyticalCardHeader,
  Card,
  CardHeader,
  MessageStrip,
  ObjectStatus,
  ProgressIndicator,
  Table,
  TableCell,
  TableHeaderCell,
  TableHeaderRow,
  TableRow,
} from "@ui5/webcomponents-react";
import { FioriObjectHeader } from "../components/Badges";
import type { BenchmarksResponse } from "../types/veritas";

export function BenchmarksPage({ data }: { data: BenchmarksResponse }) {
  const pm = data.process_mining_summary;
  const tel = data.latest_run_telemetry;
  return (
    <div className="page-grid">
      <FioriObjectHeader
        section="Process Mining & Benchmarks"
        title="BPI 2019 Process Mining & Solver Telemetry"
        subtitle="ADR-0003 isolated offline process mining JSON + measured deterministic runtime telemetry"
        mode={data.operating_mode}
        attributes={[
          { label: "Scenario", value: `${tel.scenario_id} (seed=${tel.seed})` },
          { label: "Benchmark Status", value: data.phase7_benchmark_suite_status },
          { label: "PM Engine", value: pm?.mining_engine ?? "None" },
        ]}
      />

      <MessageStrip design="Information" hideCloseButton>
        <ObjectStatus state="Information">{data.phase7_benchmark_suite_status}</ObjectStatus>{" "}
        {data.notice}
      </MessageStrip>

      <div className="kpi-grid">
        <Card
          header={
            <AnalyticalCardHeader
              titleText="MILP Solve Latency"
              subtitleText={`${tel.scenario_id} (seed=${tel.seed})`}
              value={(tel.milp_solve_time_seconds * 1000).toFixed(2)}
              scale="ms"
              state="Good"
              description={`Optimality Gap: ${tel.optimality_gap ?? "N/A"}`}
            />
          }
        />

        <Card
          header={
            <AnalyticalCardHeader
              titleText="SimPy CRN Rollouts"
              subtitleText="Common Random Numbers"
              value={String(tel.sim_replications)}
              scale="runs"
              state="Good"
              description={`CRN Pairing: ${tel.crn_enabled ? "Enabled" : "Disabled"}`}
            />
          }
        />

        <Card
          header={
            <AnalyticalCardHeader
              titleText="BPI 2019 Conformance Fitness"
              subtitleText={pm ? pm.mining_engine : "N/A"}
              value={pm ? (pm.conformance_fitness * 100).toFixed(1) : "—"}
              scale="%"
              state="Good"
              description={pm ? `Deviation Rate: ${(pm.deviation_rate * 100).toFixed(1)}%` : ""}
            />
          }
        />

        <Card
          header={
            <AnalyticalCardHeader
              titleText="P95 P2P Case Duration"
              subtitleText="BPI Challenge 2019"
              value={pm ? String(pm.p95_case_duration_days) : "—"}
              scale="days"
              state="Critical"
              description={pm ? `Mean: ${pm.mean_case_duration_days}d (${pm.total_cases} cases)` : ""}
            />
          }
        />
      </div>

      {pm && (
        <div className="two-col">
          <Card header={<CardHeader titleText="Directly-Follows Graph (DFG) Transitions" subtitleText="Sorted by P95 duration (days)" />}>
            <div className="card-body">
              <Table
                alternateRowColors
                headerRow={
                  <TableHeaderRow sticky>
                    <TableHeaderCell>Transition</TableHeaderCell>
                    <TableHeaderCell>Freq</TableHeaderCell>
                    <TableHeaderCell>Mean (d)</TableHeaderCell>
                    <TableHeaderCell>P95 (d)</TableHeaderCell>
                    <TableHeaderCell>Status</TableHeaderCell>
                  </TableHeaderRow>
                }
              >
                {pm.dfg_edges.map((e) => {
                  const isBottleneck =
                    pm.bottleneck_edge?.source_activity === e.source_activity &&
                    pm.bottleneck_edge?.target_activity === e.target_activity;
                  return (
                    <TableRow key={`${e.source_activity}->${e.target_activity}`}>
                      <TableCell>{e.source_activity} → {e.target_activity}</TableCell>
                      <TableCell>{e.frequency}</TableCell>
                      <TableCell>{e.mean_duration_days}</TableCell>
                      <TableCell><strong>{e.p95_duration_days}</strong></TableCell>
                      <TableCell>
                        {isBottleneck ? (
                          <ObjectStatus state="Negative" showDefaultIcon>BOTTLENECK</ObjectStatus>
                        ) : (
                          <ObjectStatus state="Positive">NORMAL</ObjectStatus>
                        )}
                      </TableCell>
                    </TableRow>
                  );
                })}
              </Table>
            </div>
          </Card>

          <Card header={<CardHeader titleText="Observed Purchase-to-Pay Process Variants" subtitleText="Isolated offline pm4py JSON summary" />}>
            <div className="card-body stack-md">
              {pm.top_variants.map((v, i) => (
                <div key={i} className="stack-sm">
                  <div style={{ display: "flex", justifyContent: "space-between" }}>
                    <strong>Variant {i + 1} ({v.case_count} cases)</strong>
                    <span className="mono">{(v.fraction * 100).toFixed(1)}%</span>
                  </div>
                  <ProgressIndicator
                    value={Math.round(v.fraction * 100)}
                    displayValue={`${(v.fraction * 100).toFixed(1)}%`}
                  />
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

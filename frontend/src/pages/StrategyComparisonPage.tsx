import {
  AnalyticalCardHeader,
  Card,
  CardHeader,
  FlexBox,
  IllustratedMessage,
  MessageStrip,
  ObjectStatus,
  Table,
  TableCell,
  TableHeaderCell,
  TableHeaderRow,
  TableRow,
} from "@ui5/webcomponents-react";
import { FioriObjectHeader } from "../components/Badges";
import type { StrategyComparisonResponse } from "../types/veritas";

const BREAKDOWN_COLORS: Array<[string, string]> = [
  ["procurement", "#0070f2"],
  ["expediting", "#7c3aed"],
  ["transfers", "#0891b2"],
  ["shipping", "#475569"],
  ["switching", "#e76500"],
  ["holding", "#188918"],
  ["production_disruption", "#ea580c"],
  ["late_penalty", "#aa0808"],
];

export function StrategyComparisonPage({ data }: { data: StrategyComparisonResponse }) {
  const simById = new Map(data.simulation_metrics.map((m) => [m.plan_id, m]));
  const maxCost = Math.max(
    1,
    ...data.feasible_plans.map((p) => p.deterministic_cost),
    ...data.simulation_metrics.map((m) => m.cvar_95_cost),
  );

  return (
    <div className="page-grid">
      <FioriObjectHeader
        section="Mitigation Strategy Cockpit"
        title={`Mitigation Optimization · ${data.problem.material_id}`}
        subtitle="OR-Tools MILP global optimizer cross-checked against exhaustive oracle & SimPy CRN rollouts"
        mode={data.operating_mode}
        attributes={[
          { label: "Required Quantity", value: `${data.problem.required_quantity} units` },
          { label: "On-Hand Usable", value: `${data.problem.on_hand_usable_units} units` },
          { label: "Sales Due / Hard SLA", value: `Day ${data.problem.sales_due_date_days.toFixed(1)} / Day ${data.problem.hard_sla_deadline_days.toFixed(1)}` },
          { label: "Late Penalty", value: `$${data.problem.late_penalty_per_day.toLocaleString()}/day` },
        ]}
      />

      <div className="kpi-grid">
        <Card
          header={
            <AnalyticalCardHeader
              titleText="MILP Global Optimum"
              subtitleText={data.milp_result.solver_name}
              value={
                data.milp_result.optimal_plan
                  ? data.milp_result.optimal_plan.deterministic_cost.toLocaleString()
                  : "N/A"
              }
              scale="USD"
              state="Good"
              unitOfMeasurement={data.milp_result.optimality_status}
              description={`Gap: ${data.milp_result.optimality_gap ?? "N/A"} · ${(data.milp_result.solve_time_seconds * 1000).toFixed(2)} ms`}
            />
          }
        />

        <Card
          header={
            <AnalyticalCardHeader
              titleText="Exhaustive Oracle Check"
              subtitleText={data.oracle_result?.solver_name ?? "Large Topology"}
              value={
                data.oracle_result?.optimal_plan
                  ? data.oracle_result.optimal_plan.deterministic_cost.toLocaleString()
                  : "—"
              }
              scale={data.oracle_result ? "USD" : ""}
              state="Good"
              description={
                data.oracle_result
                  ? `Status: ${data.oracle_result.optimality_status}`
                  : "Exceeded exhaustive enumeration grid cap"
              }
            />
          }
        />

        {data.crn_diagnostics && (
          <Card
            header={
              <AnalyticalCardHeader
                titleText="SimPy CRN Variance Reduction"
                subtitleText={data.crn_diagnostics.compared_plan_ids.join(" vs ")}
                value={`-${data.crn_diagnostics.variance_reduction_pct.toFixed(1)}`}
                scale="%"
                state="Good"
                trend="Down"
                description={`CRN σ²=${data.crn_diagnostics.crn_diff_variance.toLocaleString()} vs Indep. σ²=${data.crn_diagnostics.independent_diff_variance.toLocaleString()}`}
              />
            }
          />
        )}
      </div>

      <Card
        header={
          <CardHeader
            titleText="Itemized Deterministic Cost Breakdown ($)"
            subtitleText="Calculated exclusively by deterministic Python evaluator (zero LLM arithmetic)"
          />
        }
      >
        <div className="card-body stack-md">
          <FlexBox wrap="Wrap" style={{ gap: "0.75rem" }}>
            {BREAKDOWN_COLORS.map(([key, col]) => (
              <span key={key} style={{ fontSize: "0.78rem", color: col, fontWeight: 600 }}>
                ■ {key}
              </span>
            ))}
          </FlexBox>
          {data.feasible_plans.map((p) => {
            const total = Math.max(1, p.deterministic_cost);
            const widthPct = Math.min(100, (p.deterministic_cost / maxCost) * 100);
            return (
              <div key={p.plan_id} className="stack-sm">
                <FlexBox justifyContent="SpaceBetween">
                  <strong>
                    {p.plan_id} ({p.action_type})
                  </strong>
                  <span className="mono">${p.deterministic_cost.toLocaleString()}</span>
                </FlexBox>
                <div className="bar-track" style={{ width: `${Math.max(8, widthPct)}%` }}>
                  {BREAKDOWN_COLORS.map(([key, col]) => {
                    const val = p.cost_breakdown[key] ?? 0;
                    if (val <= 0) return null;
                    return (
                      <div
                        key={key}
                        className="bar-seg"
                        title={`${key}: $${val.toLocaleString()}`}
                        style={{
                          width: `${(val / total) * 100}%`,
                          backgroundColor: col,
                        }}
                      />
                    );
                  })}
                </div>
              </div>
            );
          })}
        </div>
      </Card>

      <Card
        header={
          <CardHeader
            titleText="SimPy Monte Carlo CRN Risk & Cost Comparison"
            subtitleText="95% Confidence Intervals & Tail CVaR_0.95 (explicitly estimated, never realized)"
          />
        }
      >
        <div className="card-body stack-md" style={{ overflowX: "auto" }}>
          <svg
            width={740}
            height={Math.max(140, data.simulation_metrics.length * 46 + 45)}
            style={{ background: "#f7f9fb", borderRadius: 8, border: "1px solid #d9e0e6" }}
          >
            {data.simulation_metrics.map((sim, idx) => {
              const y = 32 + idx * 44;
              const toX = (v: number) => 190 + (v / maxCost) * 510;
              return (
                <g key={sim.plan_id}>
                  <text x={12} y={y + 4} fontSize={11} fontWeight={700} fill="#1d2d3e">
                    {sim.plan_id}
                  </text>
                  <line
                    x1={toX(sim.cost_ci_95_low)}
                    y1={y}
                    x2={toX(sim.cost_ci_95_high)}
                    y2={y}
                    stroke="#0070f2"
                    strokeWidth={3}
                  />
                  <circle cx={toX(sim.expected_total_cost)} cy={y} r={5} fill="#0070f2" />
                  <circle cx={toX(sim.cvar_95_cost)} cy={y} r={5} fill="#aa0808" />
                  <text x={toX(sim.cvar_95_cost) + 8} y={y + 4} fontSize={10} fill="#aa0808">
                    CVaR95 ${Math.round(sim.cvar_95_cost).toLocaleString()}
                  </text>
                </g>
              );
            })}
            <text
              x={190}
              y={Math.max(125, data.simulation_metrics.length * 46 + 32)}
              fontSize={10}
              fill="#556b82"
            >
              SAP Blue bar = 95% Mean CI · Red dot = Tail CVaR_0.95
            </text>
          </svg>

          <Table
            alternateRowColors
            headerRow={
              <TableHeaderRow sticky>
                <TableHeaderCell>Plan ID</TableHeaderCell>
                <TableHeaderCell>Det. Cost</TableHeaderCell>
                <TableHeaderCell>Ready / Done</TableHeaderCell>
                <TableHeaderCell>Sim Mean</TableHeaderCell>
                <TableHeaderCell>Sim 95% CI</TableHeaderCell>
                <TableHeaderCell>CVaR 0.95</TableHeaderCell>
                <TableHeaderCell>SLA Miss</TableHeaderCell>
                <TableHeaderCell>Stockout</TableHeaderCell>
              </TableHeaderRow>
            }
          >
            {data.feasible_plans.map((p) => {
              const sim = simById.get(p.plan_id);
              return (
                <TableRow key={p.plan_id}>
                  <TableCell><strong>{p.plan_id}</strong></TableCell>
                  <TableCell>${p.deterministic_cost.toLocaleString()}</TableCell>
                  <TableCell>{p.material_ready_days.toFixed(1)} / {p.completion_days.toFixed(1)} d</TableCell>
                  <TableCell>{sim ? `$${sim.expected_total_cost.toLocaleString()}` : "—"}</TableCell>
                  <TableCell>
                    {sim
                      ? `[${sim.cost_ci_95_low.toLocaleString()}, ${sim.cost_ci_95_high.toLocaleString()}]`
                      : "—"}
                  </TableCell>
                  <TableCell>{sim ? `$${sim.cvar_95_cost.toLocaleString()}` : "—"}</TableCell>
                  <TableCell>{sim ? `${(sim.sla_miss_probability * 100).toFixed(1)}%` : "—"}</TableCell>
                  <TableCell>{sim ? `${(sim.stockout_probability * 100).toFixed(1)}%` : "—"}</TableCell>
                </TableRow>
              );
            })}
          </Table>
        </div>
      </Card>

      <Card header={<CardHeader titleText="Explicitly Rejected Infeasible Strategies" />}>
        <div className="card-body stack-sm">
          {data.rejected_plans.length > 0 ? (
            data.rejected_plans.map((r) => (
              <MessageStrip key={r.plan_id} design="Negative" hideCloseButton>
                <ObjectStatus state="Negative" showDefaultIcon>
                  {r.feasibility_status}
                </ObjectStatus>{" "}
                <strong>{r.plan_id}</strong> ({r.action_type}): {r.violated_constraints.join("; ")}
              </MessageStrip>
            ))
          ) : (
            <IllustratedMessage
              name="NoTasks"
              titleText="All Candidate Strategies Feasible"
              subtitleText="No hard MOQ, capacity, budget, or SLA constraints were violated under nominal parameters."
            />
          )}
        </div>
      </Card>
    </div>
  );
}

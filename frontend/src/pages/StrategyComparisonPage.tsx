import { Card, CardHeader, FlexBox, MessageStrip, Tag, Title } from "@ui5/webcomponents-react";
import { OperatingModeBadge } from "../components/Badges";
import type { StrategyComparisonResponse } from "../types/veritas";

export function StrategyComparisonPage({ data }: { data: StrategyComparisonResponse }) {
  const simById = new Map(data.simulation_metrics.map((m) => [m.plan_id, m]));
  return (
    <div className="page-grid">
      <FlexBox alignItems="Center" justifyContent="SpaceBetween" wrap="Wrap">
        <div>
          <Title level="H3">Strategy Comparison: Deterministic MILP vs. SimPy CRN</Title>
          <p className="muted">
            Material {data.problem.material_id} | Required {data.problem.required_quantity} units |
            Due Day {data.problem.sales_due_date_days.toFixed(1)} | Hard SLA Day{" "}
            {data.problem.hard_sla_deadline_days.toFixed(1)}
          </p>
        </div>
        <OperatingModeBadge mode={data.operating_mode} />
      </FlexBox>

      <div className="two-col">
        <Card header={<CardHeader titleText="MILP Global Optimizer" subtitleText={data.milp_result.solver_name} />}>
          <div className="card-body stack-sm">
            <p>
              <strong>Status:</strong> <Tag colorScheme="8">{data.milp_result.optimality_status}</Tag>
            </p>
            <p>
              <strong>Optimal Cost:</strong>{" "}
              {data.milp_result.optimal_plan
                ? `$${data.milp_result.optimal_plan.deterministic_cost.toLocaleString()}`
                : "N/A"}
            </p>
            <p>
              <strong>Optimality Gap:</strong>{" "}
              {data.milp_result.optimality_gap !== null ? data.milp_result.optimality_gap : "N/A"} |{" "}
              <strong>Solve Time:</strong> {(data.milp_result.solve_time_seconds * 1000).toFixed(2)} ms
            </p>
          </div>
        </Card>

        <Card header={<CardHeader titleText="Exhaustive Enumeration Oracle" subtitleText={data.oracle_result?.solver_name ?? "Skipped for large topology"} />}>
          <div className="card-body stack-sm">
            {data.oracle_result ? (
              <>
                <p>
                  <strong>Status:</strong>{" "}
                  <Tag colorScheme="8">{data.oracle_result.optimality_status}</Tag>
                </p>
                <p>
                  <strong>Oracle Optimum:</strong>{" "}
                  {data.oracle_result.optimal_plan
                    ? `$${data.oracle_result.optimal_plan.deterministic_cost.toLocaleString()}`
                    : "N/A"}
                </p>
              </>
            ) : (
              <p className="muted">Instance size exceeded exhaustive grid cap; MILP verified directly.</p>
            )}
          </div>
        </Card>
      </div>

      <Card header={<CardHeader titleText="Feasible Candidate Strategies (Deterministic + SimPy Monte Carlo CRN)" />}>
        <div className="card-body" style={{ overflowX: "auto" }}>
          <table className="data-table">
            <thead>
              <tr>
                <th>Plan ID</th>
                <th>Action Type</th>
                <th>Det. Cost ($)</th>
                <th>Ready / Done (d)</th>
                <th>Sim Mean ($)</th>
                <th>Sim 95% CI ($)</th>
                <th>CVaR 0.95 ($)</th>
                <th>SLA Miss %</th>
              </tr>
            </thead>
            <tbody>
              {data.feasible_plans.map((p) => {
                const sim = simById.get(p.plan_id);
                return (
                  <tr key={p.plan_id}>
                    <td>
                      <strong>{p.plan_id}</strong>
                    </td>
                    <td>{p.action_type}</td>
                    <td>${p.deterministic_cost.toLocaleString()}</td>
                    <td>
                      {p.material_ready_days.toFixed(1)} / {p.completion_days.toFixed(1)}
                    </td>
                    <td>{sim ? `$${sim.expected_total_cost.toLocaleString()}` : "—"}</td>
                    <td>
                      {sim
                        ? `[${sim.cost_ci_95_low.toLocaleString()}, ${sim.cost_ci_95_high.toLocaleString()}]`
                        : "—"}
                    </td>
                    <td>{sim ? `$${sim.cvar_95_cost.toLocaleString()}` : "—"}</td>
                    <td>{sim ? `${(sim.sla_miss_probability * 100).toFixed(1)}%` : "—"}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </Card>

      {data.rejected_plans.length > 0 && (
        <Card header={<CardHeader titleText="Explicitly Rejected Infeasible Strategies" subtitleText="Hard MOQ, capacity, budget, and SLA violations" />}>
          <div className="card-body stack-sm">
            {data.rejected_plans.map((r) => (
              <MessageStrip key={r.plan_id} design="Negative" hideCloseButton>
                <strong>{r.plan_id}</strong> ({r.action_type}):{" "}
                {r.violated_constraints.join("; ")}
              </MessageStrip>
            ))}
          </div>
        </Card>
      )}
    </div>
  );
}

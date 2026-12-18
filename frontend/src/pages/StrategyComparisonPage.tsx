import { Card, CardHeader, FlexBox, MessageStrip, Tag, Title } from "@ui5/webcomponents-react";
import { OperatingModeBadge } from "../components/Badges";
import type { StrategyComparisonResponse } from "../types/veritas";

const BREAKDOWN_COLORS: Array<[string, string]> = [
  ["procurement", "#0a6ed1"],
  ["expediting", "#7c3aed"],
  ["transfers", "#0891b2"],
  ["shipping", "#475569"],
  ["switching", "#d97706"],
  ["holding", "#107e3e"],
  ["production_disruption", "#ea580c"],
  ["late_penalty", "#bb0000"],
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
      <div className="page-hero">
        <div>
          <Title level="H3">Strategy Comparison: MILP, Cost Breakdown & SimPy CRN</Title>
          <p className="muted">
            Material {data.problem.material_id} · Required {data.problem.required_quantity} units ·
            Due Day {data.problem.sales_due_date_days.toFixed(1)} · Hard SLA Day{" "}
            {data.problem.hard_sla_deadline_days.toFixed(1)}
          </p>
        </div>
        <OperatingModeBadge mode={data.operating_mode} />
      </div>

      <div className="kpi-grid">
        <Card header={<CardHeader titleText="MILP Global Optimizer" subtitleText={data.milp_result.solver_name} />}>
          <div className="card-body">
            <div className="kpi-value ok">{data.milp_result.optimality_status}</div>
            <p className="muted">
              Cost:{" "}
              {data.milp_result.optimal_plan
                ? `$${data.milp_result.optimal_plan.deterministic_cost.toLocaleString()}`
                : "N/A"}{" "}
              · Gap: {data.milp_result.optimality_gap ?? "N/A"} ·{" "}
              {(data.milp_result.solve_time_seconds * 1000).toFixed(2)} ms
            </p>
          </div>
        </Card>

        <Card header={<CardHeader titleText="Exhaustive Small-Instance Oracle" subtitleText={data.oracle_result?.solver_name ?? "Large instance"} />}>
          <div className="card-body">
            {data.oracle_result ? (
              <>
                <div className="kpi-value ok">{data.oracle_result.optimality_status}</div>
                <p className="muted">
                  Oracle Optimum:{" "}
                  {data.oracle_result.optimal_plan
                    ? `$${data.oracle_result.optimal_plan.deterministic_cost.toLocaleString()}`
                    : "N/A"}
                </p>
              </>
            ) : (
              <p className="muted">MILP verified directly (exceeded exhaustive grid cap).</p>
            )}
          </div>
        </Card>

        {data.crn_diagnostics && (
          <Card
            header={
              <CardHeader
                titleText="CRN Variance Reduction Proof"
                subtitleText={data.crn_diagnostics.compared_plan_ids.join(" vs ")}
              />
            }
          >
            <div className="card-body">
              <div className="kpi-value ok">
                -{data.crn_diagnostics.variance_reduction_pct.toFixed(1)}% Var
              </div>
              <p className="muted">
                CRN σ²={data.crn_diagnostics.crn_diff_variance.toLocaleString()} vs Independent σ²=
                {data.crn_diagnostics.independent_diff_variance.toLocaleString()}
              </p>
            </div>
          </Card>
        )}
      </div>

      <Card header={<CardHeader titleText="Itemized Deterministic Cost Breakdown ($)" subtitleText="Computed deterministically by evaluate_allocation_plan" />}>
        <div className="card-body stack-md">
          <FlexBox wrap="Wrap" style={{ gap: "0.6rem" }}>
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

      <Card header={<CardHeader titleText="SimPy Monte Carlo CRN Distribution (95% CI & CVaR_0.95)" />}>
        <div className="card-body" style={{ overflowX: "auto" }}>
          <svg width={740} height={Math.max(140, data.simulation_metrics.length * 46 + 45)} style={{ background: "#f8fafd", borderRadius: 8 }}>
            {data.simulation_metrics.map((sim, idx) => {
              const y = 32 + idx * 44;
              const toX = (v: number) => 190 + (v / maxCost) * 510;
              return (
                <g key={sim.plan_id}>
                  <text x={12} y={y + 4} fontSize={11} fontWeight={700} fill="#1e293b">
                    {sim.plan_id}
                  </text>
                  <line
                    x1={toX(sim.cost_ci_95_low)}
                    y1={y}
                    x2={toX(sim.cost_ci_95_high)}
                    y2={y}
                    stroke="#0a6ed1"
                    strokeWidth={3}
                  />
                  <circle cx={toX(sim.expected_total_cost)} cy={y} r={5} fill="#0a6ed1" />
                  <circle cx={toX(sim.cvar_95_cost)} cy={y} r={5} fill="#bb0000" />
                  <text x={toX(sim.cvar_95_cost) + 8} y={y + 4} fontSize={10} fill="#bb0000">
                    CVaR95 ${Math.round(sim.cvar_95_cost).toLocaleString()}
                  </text>
                </g>
              );
            })}
            <text x={190} y={Math.max(125, data.simulation_metrics.length * 46 + 32)} fontSize={10} fill="#475569">
              Blue bar = 95% Mean CI · Red dot = Tail CVaR_0.95 (explicitly estimated, never realized)
            </text>
          </svg>

          <table className="data-table" style={{ marginTop: "0.75rem" }}>
            <thead>
              <tr>
                <th>Plan ID</th>
                <th>Det. Cost ($)</th>
                <th>Ready / Done (d)</th>
                <th>Sim Mean ($)</th>
                <th>95% CI ($)</th>
                <th>CVaR 0.95 ($)</th>
                <th>SLA Miss %</th>
                <th>Stockout %</th>
              </tr>
            </thead>
            <tbody>
              {data.feasible_plans.map((p) => {
                const sim = simById.get(p.plan_id);
                return (
                  <tr key={p.plan_id}>
                    <td><strong>{p.plan_id}</strong></td>
                    <td>${p.deterministic_cost.toLocaleString()}</td>
                    <td>{p.material_ready_days.toFixed(1)} / {p.completion_days.toFixed(1)}</td>
                    <td>{sim ? `$${sim.expected_total_cost.toLocaleString()}` : "—"}</td>
                    <td>
                      {sim
                        ? `[${sim.cost_ci_95_low.toLocaleString()}, ${sim.cost_ci_95_high.toLocaleString()}]`
                        : "—"}
                    </td>
                    <td>{sim ? `$${sim.cvar_95_cost.toLocaleString()}` : "—"}</td>
                    <td>{sim ? `${(sim.sla_miss_probability * 100).toFixed(1)}%` : "—"}</td>
                    <td>{sim ? `${(sim.stockout_probability * 100).toFixed(1)}%` : "—"}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </Card>

      {data.rejected_plans.length > 0 && (
        <Card header={<CardHeader titleText="Explicitly Rejected Infeasible Strategies" />}>
          <div className="card-body stack-sm">
            {data.rejected_plans.map((r) => (
              <MessageStrip key={r.plan_id} design="Negative" hideCloseButton>
                <Tag colorScheme="2">{r.feasibility_status}</Tag> <strong>{r.plan_id}</strong> (
                {r.action_type}): {r.violated_constraints.join("; ")}
              </MessageStrip>
            ))}
          </div>
        </Card>
      )}
    </div>
  );
}

import { useEffect, useState } from "react";
import {
  AnalyticalCardHeader,
  Button,
  Card,
  CardHeader,
  FlexBox,
  Input,
  Label,
  MessageStrip,
  ObjectStatus,
  ProgressIndicator,
  SegmentedButton,
  SegmentedButtonItem,
  Slider,
  Table,
  TableCell,
  TableHeaderCell,
  TableHeaderRow,
  TableRow,
} from "@ui5/webcomponents-react";
import { veritasApi } from "../api/client";
import { CertificateBadge, FioriObjectHeader, VerdictBadge } from "../components/Badges";
import type {
  InteractivePerturbationResponse,
  NormType,
  RobustnessLabResponse,
} from "../types/veritas";

const LINE_COLORS = ["#0070f2", "#188918", "#e76500", "#aa0808", "#7c3aed"];
const REGION_COLORS = ["#dbeafe", "#dcfce7", "#fef3c7", "#ede9fe", "#fce7f3"];

export function RobustnessLaboratoryPage({ data }: { data: RobustnessLabResponse }) {
  const ltBound = data.slider_bounds[0];
  const priceBound = data.slider_bounds[1];

  const [deltaLt, setDeltaLt] = useState(0);
  const [deltaPrice, setDeltaPrice] = useState(0);
  const [epsilon, setEpsilon] = useState(data.epsilon_exact?.epsilon_regret_threshold ?? 500);
  const [normType, setNormType] = useState<NormType>(data.pwa_exact.norm_type);
  const [pert, setPert] = useState<InteractivePerturbationResponse | null>(null);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    veritasApi
      .perturbRobustness({
        delta_incumbent_lead_time_days: deltaLt,
        delta_backup_unit_price_usd: deltaPrice,
        epsilon_regret: epsilon,
        norm_type: normType,
      })
      .then((res) => {
        if (!cancelled) setPert(res);
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [deltaLt, deltaPrice, epsilon, normType]);

  // 1D Sensitivity sweep coordinates
  const planIds = Object.keys(data.sensitivity_sweep[0]?.costs_by_plan_id ?? {});
  const allCosts = data.sensitivity_sweep.flatMap((pt) => Object.values(pt.costs_by_plan_id));
  const minC = Math.min(...allCosts, 0);
  const maxC = Math.max(...allCosts, 1);
  const minX = data.sensitivity_sweep[0]?.delta_lead_time_days ?? -8;
  const maxX = data.sensitivity_sweep[data.sensitivity_sweep.length - 1]?.delta_lead_time_days ?? 16;
  const toSvgX = (x: number) => 58 + ((x - minX) / Math.max(1e-6, maxX - minX)) * 490;
  const toSvgY = (c: number) => 195 - ((c - minC) / Math.max(1e-6, maxC - minC)) * 155;

  // 2D Phase Diagram coordinates
  const gridLts = Array.from(new Set(data.phase_grid.map((p) => p.delta_lead_time_days))).sort(
    (a, b) => a - b,
  );
  const gridPrices = Array.from(
    new Set(data.phase_grid.map((p) => p.delta_backup_unit_price_usd)),
  ).sort((a, b) => a - b);
  const uniqueWinners = Array.from(
    new Set(data.phase_grid.map((p) => p.winner_id).filter((x): x is string => x !== null)),
  );
  const winnerColor = new Map(
    uniqueWinners.map((id, i) => [id, REGION_COLORS[i % REGION_COLORS.length]]),
  );
  const gMinLt = gridLts[0] ?? -8;
  const gMaxLt = gridLts[gridLts.length - 1] ?? 12;
  const gMinPr = gridPrices[0] ?? -25;
  const gMaxPr = gridPrices[gridPrices.length - 1] ?? 35;
  const phaseX = (lt: number) => 60 + ((lt - gMinLt) / Math.max(1e-6, gMaxLt - gMinLt)) * 430;
  const phaseY = (pr: number) => 225 - ((pr - gMinPr) / Math.max(1e-6, gMaxPr - gMinPr)) * 190;
  const cellW = 430 / Math.max(1, gridLts.length - 1);
  const cellH = 190 / Math.max(1, gridPrices.length - 1);

  const finiteEps = data.epsilon_curve.filter((e) => !e.is_infinite);
  const maxEpsX = Math.max(1, ...data.epsilon_curve.map((e) => e.epsilon));
  const maxEpsR = Math.max(1, ...finiteEps.map((e) => e.epsilon_radius));

  return (
    <div className="page-grid">
      <FioriObjectHeader
        section="Decision Robustness Lab"
        title="Decision Robustness Laboratory (Stages A–F)"
        subtitle="Unit-consistent exact PWA boundaries, epistemic certification badges, and live perturbation sliders"
        mode={data.operating_mode}
        verdict={data.policy_decision.verdict}
        attributes={[
          { label: "Nominal Winner", value: data.pwa_exact.selected_action_id ?? "NONE" },
          { label: "Flip Mechanism", value: data.pwa_exact.flip_mechanism },
          { label: "Closest Rival", value: data.pwa_exact.closest_rival_action_id ?? "None" },
          { label: "Dominant Driver", value: data.pwa_exact.dominant_parameter ?? "None" },
        ]}
      />

      <div className="kpi-grid">
        <Card
          header={
            <AnalyticalCardHeader
              titleText="Exact PWA Radius r*(x)"
              subtitleText={`Norm: ${data.pwa_exact.norm_type}`}
              value={data.pwa_exact.is_infinite_radius ? "∞" : data.pwa_exact.radius.toFixed(4)}
              state="Good"
              description={data.pwa_exact.counterfactual_summary}
            />
          }
        >
          <div className="card-body">
            <CertificateBadge cert={data.pwa_exact.certificate_type} />
          </div>
        </Card>

        <Card
          header={
            <AnalyticalCardHeader
              titleText="ε-Regret Radius r*_ε(x)"
              subtitleText={`ε = $${data.regret_metrics.epsilon_threshold.toLocaleString()}`}
              value={
                data.epsilon_exact
                  ? data.epsilon_exact.is_infinite_radius
                    ? "∞"
                    : data.epsilon_exact.radius.toFixed(4)
                  : "—"
              }
              state="Good"
              description={`E[Regret]=$${data.regret_metrics.expected_regret.toFixed(1)} · CVaR_95=$${data.regret_metrics.cvar_95_regret.toFixed(1)}`}
            />
          }
        >
          <div className="card-body">
            {data.epsilon_exact && <CertificateBadge cert={data.epsilon_exact.certificate_type} />}
          </div>
        </Card>

        <Card
          header={
            <AnalyticalCardHeader
              titleText="SimPy Nonlinear Upper Bound"
              subtitleText="Constructive counterexample"
              value={data.sim_upper_bound ? data.sim_upper_bound.radius.toFixed(4) : "None"}
              state="Critical"
              description="Verified flip in nonlinear evaluator (never claims lower bound)"
            />
          }
        >
          <div className="card-body">
            {data.sim_upper_bound && (
              <CertificateBadge cert={data.sim_upper_bound.certificate_type} />
            )}
          </div>
        </Card>

        <Card
          header={
            <AnalyticalCardHeader
              titleText="Local Heuristic Sensitivity"
              subtitleText="Finite-difference Jacobian"
              value={
                data.sim_heuristic
                  ? data.sim_heuristic.is_infinite_radius
                    ? "∞"
                    : data.sim_heuristic.radius.toFixed(4)
                  : "—"
              }
              state="Error"
              description="Local sensitivity estimate only; never a mathematical certificate"
            />
          }
        >
          <div className="card-body">
            {data.sim_heuristic && <CertificateBadge cert={data.sim_heuristic.certificate_type} />}
          </div>
        </Card>
      </div>

      <div className="two-col">
        {data.unit_invariance_check && (
          <MessageStrip
            design={data.unit_invariance_check.is_invariant ? "Positive" : "Negative"}
            hideCloseButton
          >
            <strong>Unit-Invariance Verified (Risk R3):</strong> r*(days) ={" "}
            {data.unit_invariance_check.radius_days.toFixed(6)} vs r*(hours) ={" "}
            {data.unit_invariance_check.radius_hours.toFixed(6)} (|Δ| ={" "}
            {data.unit_invariance_check.abs_difference.toExponential(2)})
          </MessageStrip>
        )}
        {data.mahalanobis_radius !== null && (
          <MessageStrip design="Information" hideCloseButton>
            <strong>Correlated Mahalanobis Coverage:</strong> r_M ={" "}
            {data.mahalanobis_radius.toFixed(4)} · Gaussian χ²₂ Coverage ={" "}
            {data.mahalanobis_chi2_coverage !== null
              ? `${(data.mahalanobis_chi2_coverage * 100).toFixed(1)}%`
              : "—"}{" "}
            · Chebyshev LB ={" "}
            {data.chebyshev_coverage_lower_bound !== null
              ? `${(data.chebyshev_coverage_lower_bound * 100).toFixed(1)}%`
              : "—"}
          </MessageStrip>
        )}
      </div>

      <Card
        header={
          <CardHeader
            titleText="Interactive SAP Fiori Perturbation Workbench"
            subtitleText={
              loading
                ? "Evaluating exact backend allocation & PWA robustness..."
                : "UI5 Sliders synchronized live with POST /api/v1/robustness/perturb"
            }
          />
        }
      >
        <div className="card-body stack-md">
          <div className="form-grid">
            <div>
              <Label showColon>
                Δ Incumbent Lead Time ({ltBound?.unit ?? "days"}) ={" "}
                <strong>{deltaLt >= 0 ? `+${deltaLt.toFixed(2)}` : deltaLt.toFixed(2)}</strong>
              </Label>
              <Slider
                min={ltBound?.min_delta ?? -8}
                max={ltBound?.max_delta ?? 20}
                step={ltBound?.step ?? 0.25}
                value={deltaLt}
                showTooltip
                onInput={(e) => setDeltaLt(e.target.value)}
                onChange={(e) => setDeltaLt(e.target.value)}
              />
            </div>

            <div>
              <Label showColon>
                Δ Backup Unit Price ({priceBound?.unit ?? "USD/unit"}) ={" "}
                <strong>{deltaPrice >= 0 ? `+${deltaPrice.toFixed(1)}` : deltaPrice.toFixed(1)}</strong>
              </Label>
              <Slider
                min={priceBound?.min_delta ?? -30}
                max={priceBound?.max_delta ?? 60}
                step={priceBound?.step ?? 1}
                value={deltaPrice}
                showTooltip
                onInput={(e) => setDeltaPrice(e.target.value)}
                onChange={(e) => setDeltaPrice(e.target.value)}
              />
            </div>

            <div>
              <Label showColon>Standardized Norm</Label>
              <div style={{ marginTop: "0.35rem" }}>
                <SegmentedButton
                  onSelectionChange={(e) => {
                    const val = e.detail.selectedItems[0]?.dataset.norm as NormType | undefined;
                    if (val) setNormType(val);
                  }}
                >
                  {(["L2", "L1", "LINF", "MAHALANOBIS"] as const).map((n) => (
                    <SegmentedButtonItem key={n} data-norm={n} selected={normType === n}>
                      {n === "MAHALANOBIS" ? "Σ⁻¹" : n}
                    </SegmentedButtonItem>
                  ))}
                </SegmentedButton>
              </div>
            </div>

            <div>
              <Label showColon>Materiality ε-Regret ($)</Label>
              <Input
                value={String(epsilon)}
                onInput={(e) => setEpsilon(Math.max(0, Number(e.target.value) || 0))}
                style={{ width: "100%" }}
              />
            </div>
          </div>

          <FlexBox style={{ gap: "0.75rem" }} wrap="Wrap">
            <Button
              design="Default"
              icon="refresh"
              onClick={() => {
                setDeltaLt(0);
                setDeltaPrice(0);
              }}
            >
              Reset to Nominal (δ = 0)
            </Button>
            {data.pwa_exact.counterfactual_delta && (
              <Button
                design="Attention"
                icon="alert"
                onClick={() => {
                  const cf = data.pwa_exact.counterfactual_delta;
                  if (cf) {
                    setDeltaLt(Number((cf[0] * 1.1).toFixed(2)));
                    setDeltaPrice(Number((cf[1] * 1.1).toFixed(2)));
                  }
                }}
              >
                Jump Just Past Flip Boundary (1.1 × δ*)
              </Button>
            )}
          </FlexBox>

          {pert && (
            <>
              <MessageStrip
                design={pert.decision_flipped ? "Negative" : "Positive"}
                hideCloseButton
              >
                ||δ|| ({pert.norm_type}) = <strong>{pert.standardized_radius.toFixed(4)}</strong> |
                Exact r* ={" "}
                <strong>{pert.is_infinite_exact_radius ? "∞" : pert.exact_radius.toFixed(4)}</strong>{" "}
                | r*_ε ={" "}
                <strong>
                  {pert.is_infinite_epsilon_radius ? "∞" : pert.epsilon_radius.toFixed(4)}
                </strong>{" "}
                | Winner: <strong>{pert.nominal_winner_id}</strong> →{" "}
                <strong>{pert.perturbed_winner_id ?? "INFEASIBLE"}</strong> | Realized Regret:{" "}
                <strong>${pert.realized_regret.toLocaleString()}</strong>
                {pert.chi2_coverage_at_delta !== null &&
                  ` | χ²(${pert.standardized_radius.toFixed(2)}): ${(pert.chi2_coverage_at_delta * 100).toFixed(1)}%`}
              </MessageStrip>

              <Table
                alternateRowColors
                headerRow={
                  <TableHeaderRow sticky>
                    <TableHeaderCell>Mitigation Plan</TableHeaderCell>
                    <TableHeaderCell>Action Type</TableHeaderCell>
                    <TableHeaderCell>Perturbed Cost</TableHeaderCell>
                    <TableHeaderCell>Feasible at x + δ?</TableHeaderCell>
                    <TableHeaderCell>Constraint Violations</TableHeaderCell>
                  </TableHeaderRow>
                }
              >
                {pert.action_evaluations.map((ev) => (
                  <TableRow key={ev.plan_id} navigated={ev.plan_id === pert.perturbed_winner_id}>
                    <TableCell>
                      <FlexBox alignItems="Center" style={{ gap: "0.45rem" }}>
                        <strong>{ev.plan_id}</strong>
                        {ev.plan_id === pert.perturbed_winner_id && (
                          <ObjectStatus state="Positive" showDefaultIcon>
                            OPTIMAL
                          </ObjectStatus>
                        )}
                      </FlexBox>
                    </TableCell>
                    <TableCell>{ev.action_type}</TableCell>
                    <TableCell>${ev.perturbed_cost.toLocaleString()}</TableCell>
                    <TableCell>
                      <ObjectStatus state={ev.is_feasible ? "Positive" : "Negative"} showDefaultIcon>
                        {ev.is_feasible ? "FEASIBLE" : "INFEASIBLE"}
                      </ObjectStatus>
                    </TableCell>
                    <TableCell>{ev.violated_constraints.join("; ") || "—"}</TableCell>
                  </TableRow>
                ))}
              </Table>
            </>
          )}
        </div>
      </Card>

      <div className="two-col">
        <Card
          header={
            <CardHeader
              titleText="2D Decision-Boundary & Feasibility Phase Map"
              subtitleText="Regions colored by optimal action over (Δ lead time, Δ backup price); dashed ellipse = r*(x)"
            />
          }
        >
          <div className="card-body" style={{ overflowX: "auto" }}>
            <svg width={520} height={265} style={{ background: "#ffffff", borderRadius: 8, border: "1px solid #d9e0e6" }}>
              {data.phase_grid.map((pt, i) => {
                const fill = pt.winner_id ? (winnerColor.get(pt.winner_id) ?? "#e2e8f0") : "#fee2e2";
                return (
                  <rect
                    key={i}
                    x={phaseX(pt.delta_lead_time_days) - cellW / 2}
                    y={phaseY(pt.delta_backup_unit_price_usd) - cellH / 2}
                    width={cellW + 0.5}
                    height={cellH + 0.5}
                    fill={fill}
                    opacity={pt.is_nominal_winner_feasible ? 0.92 : 0.45}
                  />
                );
              })}
              <circle cx={phaseX(0)} cy={phaseY(0)} r={4.5} fill="#1d2d3e" />
              {!data.pwa_exact.is_infinite_radius && ltBound && priceBound && (
                <ellipse
                  cx={phaseX(0)}
                  cy={phaseY(0)}
                  rx={
                    (data.pwa_exact.radius * ltBound.scale / Math.max(1e-6, gMaxLt - gMinLt)) * 430
                  }
                  ry={
                    (data.pwa_exact.radius * priceBound.scale / Math.max(1e-6, gMaxPr - gMinPr)) *
                    190
                  }
                  fill="none"
                  stroke="#1d2d3e"
                  strokeWidth={2}
                  strokeDasharray="5 3"
                />
              )}
              <circle
                cx={phaseX(deltaLt)}
                cy={phaseY(deltaPrice)}
                r={6}
                fill="#aa0808"
                stroke="#ffffff"
                strokeWidth={2}
              />
              <text x={275} y={252} textAnchor="middle" fontSize={11} fill="#354a5f">
                Δ Lead Time (days) [{gMinLt} .. {gMaxLt}] · Y: Δ Price (${gMinPr} .. ${gMaxPr})
              </text>
            </svg>
            <FlexBox wrap="Wrap" style={{ gap: "0.45rem", marginTop: "0.5rem" }}>
              {uniqueWinners.map((id) => (
                <span
                  key={id}
                  style={{
                    background: winnerColor.get(id),
                    padding: "0.15rem 0.5rem",
                    borderRadius: 6,
                    fontSize: "0.75rem",
                    fontWeight: 600,
                  }}
                >
                  {id}
                </span>
              ))}
              <span style={{ fontSize: "0.75rem", color: "#aa0808", fontWeight: 700 }}>
                ● Live Slider (δ)
              </span>
            </FlexBox>
          </div>
        </Card>

        <Card
          header={
            <CardHeader
              titleText="1D Lead-Time Sensitivity Sweep & Stage E ε-Regret Curve"
              subtitleText="Action costs vs Δ lead time (top) · r*_ε monotonicity (bottom)"
            />
          }
        >
          <div className="card-body stack-md" style={{ overflowX: "auto" }}>
            <svg width={580} height={225} style={{ background: "#f7f9fb", borderRadius: 8, border: "1px solid #d9e0e6" }}>
              <line x1={58} y1={195} x2={548} y2={195} stroke="#64748b" />
              <line x1={58} y1={40} x2={58} y2={195} stroke="#64748b" />
              <text x={52} y={45} textAnchor="end" fontSize={9.5} fill="#556b82">
                ${Math.round(maxC / 1000)}k
              </text>
              <text x={52} y={195} textAnchor="end" fontSize={9.5} fill="#556b82">
                ${Math.round(minC / 1000)}k
              </text>
              <line
                x1={toSvgX(deltaLt)}
                y1={40}
                x2={toSvgX(deltaLt)}
                y2={195}
                stroke="#1d2d3e"
                strokeDasharray="4 4"
              />
              {planIds.map((pid, idx) => {
                const pts = data.sensitivity_sweep
                  .map(
                    (pt) =>
                      `${toSvgX(pt.delta_lead_time_days)},${toSvgY(pt.costs_by_plan_id[pid] ?? 0)}`,
                  )
                  .join(" ");
                return (
                  <polyline
                    key={pid}
                    fill="none"
                    stroke={LINE_COLORS[idx % LINE_COLORS.length]}
                    strokeWidth={2.2}
                    points={pts}
                  />
                );
              })}
              <text x={305} y={216} textAnchor="middle" fontSize={10.5} fill="#354a5f">
                Δ Lead Time (days) [{minX} .. {maxX}] · dashed = live slider ({deltaLt.toFixed(1)}d)
              </text>
            </svg>

            {finiteEps.length > 0 && (
              <svg width={580} height={135} style={{ background: "#f7f9fb", borderRadius: 8, border: "1px solid #d9e0e6" }}>
                <line x1={58} y1={105} x2={548} y2={105} stroke="#64748b" />
                <line x1={58} y1={20} x2={58} y2={105} stroke="#64748b" />
                <polyline
                  fill="none"
                  stroke="#188918"
                  strokeWidth={2.5}
                  points={finiteEps
                    .map(
                      (pt) =>
                        `${58 + (pt.epsilon / maxEpsX) * 490},${105 - (pt.epsilon_radius / maxEpsR) * 80}`,
                    )
                    .join(" ")}
                />
                {finiteEps.map((pt) => (
                  <circle
                    key={pt.epsilon}
                    cx={58 + (pt.epsilon / maxEpsX) * 490}
                    cy={105 - (pt.epsilon_radius / maxEpsR) * 80}
                    r={3.5}
                    fill="#188918"
                  />
                ))}
                <text x={305} y={124} textAnchor="middle" fontSize={10.5} fill="#354a5f">
                  Stage E Monotonicity: ε-Regret Threshold ($0 .. ${maxEpsX}) → r*_ε (max{" "}
                  {maxEpsR.toFixed(2)})
                </text>
              </svg>
            )}
          </div>
        </Card>
      </div>

      <Card header={<CardHeader titleText="Stage F Selective Verification Policy & Value-of-Information (VOI) Ranking" />}>
        <div className="card-body stack-sm">
          <FlexBox alignItems="Center" style={{ gap: "0.75rem" }}>
            <strong>Verdict:</strong>
            <VerdictBadge verdict={data.policy_decision.verdict} />
            <span className="muted">
              Certified Effective Radius: {data.policy_decision.effective_radius.toFixed(4)}
            </span>
          </FlexBox>
          <ul className="clean-list">
            {data.policy_decision.reasons.map((r, i) => (
              <li key={i}>{r}</li>
            ))}
          </ul>
          <Table
            alternateRowColors
            headerRow={
              <TableHeaderRow sticky>
                <TableHeaderCell>Parameter</TableHeaderCell>
                <TableHeaderCell>Directional Attribution Share</TableHeaderCell>
                <TableHeaderCell>|δ*| at Boundary</TableHeaderCell>
                <TableHeaderCell>Observability Status</TableHeaderCell>
              </TableHeaderRow>
            }
          >
            {data.policy_decision.voi_ranking.map((v) => (
              <TableRow key={v.parameter_name}>
                <TableCell><strong>{v.parameter_name}</strong></TableCell>
                <TableCell>
                  <ProgressIndicator
                    value={Math.round(v.attribution_share * 100)}
                    displayValue={`${(v.attribution_share * 100).toFixed(1)}%`}
                    style={{ minWidth: 160 }}
                  />
                </TableCell>
                <TableCell>{v.abs_delta_at_boundary.toFixed(3)}</TableCell>
                <TableCell>
                  <ObjectStatus state={v.is_imputed_or_uncertain ? "Critical" : "Positive"} showDefaultIcon>
                    {v.is_imputed_or_uncertain ? "UNCERTAIN / HIGH VOI" : "VERIFIED"}
                  </ObjectStatus>
                </TableCell>
              </TableRow>
            ))}
          </Table>
        </div>
      </Card>
    </div>
  );
}

import { useEffect, useState } from "react";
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
  Title,
} from "@ui5/webcomponents-react";
import { veritasApi } from "../api/client";
import { CertificateBadge, OperatingModeBadge, VerdictBadge } from "../components/Badges";
import type {
  InteractivePerturbationResponse,
  NormType,
  RobustnessLabResponse,
} from "../types/veritas";

const LINE_COLORS = ["#0a6ed1", "#107e3e", "#e9730c", "#bb0000", "#7c3aed"];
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

  // Epsilon curve coordinates
  const finiteEps = data.epsilon_curve.filter((e) => !e.is_infinite);
  const maxEpsX = Math.max(1, ...data.epsilon_curve.map((e) => e.epsilon));
  const maxEpsR = Math.max(1, ...finiteEps.map((e) => e.epsilon_radius));

  return (
    <div className="page-grid">
      <div className="page-hero">
        <div>
          <Title level="H3">Decision Robustness Laboratory (Stages A–F)</Title>
          <p className="muted">
            2D phase boundaries, unit-invariance check, Mahalanobis χ² coverage, and live
            perturbation sliders
          </p>
        </div>
        <FlexBox alignItems="Center" style={{ gap: "0.5rem" }}>
          <OperatingModeBadge mode={data.operating_mode} />
          <VerdictBadge verdict={data.policy_decision.verdict} />
        </FlexBox>
      </div>

      <div className="kpi-grid">
        <Card
          header={
            <CardHeader
              titleText="Exact PWA Radius r*(x)"
              subtitleText={`Norm: ${data.pwa_exact.norm_type}`}
            />
          }
        >
          <div className="card-body stack-sm">
            <div className="kpi-value ok">
              {data.pwa_exact.is_infinite_radius ? "∞" : data.pwa_exact.radius.toFixed(4)}
            </div>
            <CertificateBadge cert={data.pwa_exact.certificate_type} />
            <p className="muted">{data.pwa_exact.counterfactual_summary}</p>
          </div>
        </Card>

        <Card
          header={
            <CardHeader
              titleText="ε-Regret Radius r*_ε(x)"
              subtitleText={`ε = $${data.regret_metrics.epsilon_threshold.toLocaleString()}`}
            />
          }
        >
          <div className="card-body stack-sm">
            <div className="kpi-value">
              {data.epsilon_exact
                ? data.epsilon_exact.is_infinite_radius
                  ? "∞"
                  : data.epsilon_exact.radius.toFixed(4)
                : "—"}
            </div>
            {data.epsilon_exact && <CertificateBadge cert={data.epsilon_exact.certificate_type} />}
            <p className="muted">
              E[Regret]=${data.regret_metrics.expected_regret.toFixed(1)} · CVaR_95=$
              {data.regret_metrics.cvar_95_regret.toFixed(1)}
            </p>
          </div>
        </Card>

        <Card header={<CardHeader titleText="SimPy Nonlinear Upper Bound" subtitleText="Constructive counterexample" />}>
          <div className="card-body stack-sm">
            <div className="kpi-value warn">
              {data.sim_upper_bound ? data.sim_upper_bound.radius.toFixed(4) : "None Found"}
            </div>
            {data.sim_upper_bound && (
              <CertificateBadge cert={data.sim_upper_bound.certificate_type} />
            )}
            <p className="muted">Verified flip in nonlinear evaluator (never claims lower bound)</p>
          </div>
        </Card>

        <Card header={<CardHeader titleText="Local Heuristic Sensitivity" subtitleText="Finite-difference estimate" />}>
          <div className="card-body stack-sm">
            <div className="kpi-value">
              {data.sim_heuristic
                ? data.sim_heuristic.is_infinite_radius
                  ? "∞"
                  : data.sim_heuristic.radius.toFixed(4)
                : "—"}
            </div>
            {data.sim_heuristic && <CertificateBadge cert={data.sim_heuristic.certificate_type} />}
            <p className="muted">Local Jacobian estimate only; never a formal certificate</p>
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
            titleText="Interactive Perturbation Sliders (Synchronized with Backend)"
            subtitleText={
              loading
                ? "Evaluating exact perturbation via POST /api/v1/robustness/perturb..."
                : "Every slider move calls backend evaluate_allocation_plan + PWA robustness solver"
            }
          />
        }
      >
        <div className="card-body stack-md">
          <div className="form-grid">
            <div>
              <Label>
                Δ Incumbent Lead Time ({ltBound?.unit ?? "days"}):{" "}
                <strong>
                  {deltaLt >= 0 ? "+" : ""}
                  {deltaLt.toFixed(2)}
                </strong>{" "}
                (nominal {ltBound?.nominal_value ?? 0}d, scale s₁={ltBound?.scale.toFixed(2)})
              </Label>
              <input
                className="range-slider"
                type="range"
                min={ltBound?.min_delta ?? -8}
                max={ltBound?.max_delta ?? 20}
                step={ltBound?.step ?? 0.25}
                value={deltaLt}
                onChange={(e) => setDeltaLt(Number(e.target.value))}
              />
            </div>

            <div>
              <Label>
                Δ Backup Unit Price ({priceBound?.unit ?? "USD/unit"}):{" "}
                <strong>
                  {deltaPrice >= 0 ? "+" : ""}
                  {deltaPrice.toFixed(1)}
                </strong>{" "}
                (nominal ${priceBound?.nominal_value ?? 0}, scale s₂={priceBound?.scale.toFixed(2)})
              </Label>
              <input
                className="range-slider"
                type="range"
                min={priceBound?.min_delta ?? -30}
                max={priceBound?.max_delta ?? 60}
                step={priceBound?.step ?? 1}
                value={deltaPrice}
                onChange={(e) => setDeltaPrice(Number(e.target.value))}
              />
            </div>

            <div>
              <Label>Standardized Norm Type</Label>
              <Select
                style={{ width: "100%" }}
                onChange={(e) => {
                  const val = e.detail.selectedOption?.dataset.value as NormType | undefined;
                  if (val) setNormType(val);
                }}
              >
                <Option data-value="L2" selected={normType === "L2"}>
                  Weighted L2 (Diagonal S)
                </Option>
                <Option data-value="L1" selected={normType === "L1"}>
                  Weighted L1
                </Option>
                <Option data-value="LINF" selected={normType === "LINF"}>
                  Weighted L∞
                </Option>
                <Option data-value="MAHALANOBIS" selected={normType === "MAHALANOBIS"}>
                  Mahalanobis (Σ⁻¹)
                </Option>
              </Select>
            </div>

            <div>
              <Label>Materiality ε-Regret ($)</Label>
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

              <table className="data-table">
                <thead>
                  <tr>
                    <th>Plan ID</th>
                    <th>Action Type</th>
                    <th>Perturbed Cost ($)</th>
                    <th>Feasible at x + δ?</th>
                    <th>Violations</th>
                  </tr>
                </thead>
                <tbody>
                  {pert.action_evaluations.map((ev) => (
                    <tr key={ev.plan_id}>
                      <td>
                        <strong>{ev.plan_id}</strong>{" "}
                        {ev.plan_id === pert.perturbed_winner_id && (
                          <Tag colorScheme="8">OPTIMAL</Tag>
                        )}
                      </td>
                      <td>{ev.action_type}</td>
                      <td>${ev.perturbed_cost.toLocaleString()}</td>
                      <td>
                        <Tag colorScheme={ev.is_feasible ? "8" : "2"}>
                          {ev.is_feasible ? "FEASIBLE" : "INFEASIBLE"}
                        </Tag>
                      </td>
                      <td>{ev.violated_constraints.join("; ") || "—"}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </>
          )}
        </div>
      </Card>

      <div className="two-col">
        <Card
          header={
            <CardHeader
              titleText="2D Decision-Boundary & Feasibility Phase Map"
              subtitleText="Regions colored by optimal action over (Δ lead time, Δ backup price); black circle = r*(x)"
            />
          }
        >
          <div className="card-body" style={{ overflowX: "auto" }}>
            <svg width={520} height={265} style={{ background: "#ffffff", borderRadius: 8, border: "1px solid #dce3ec" }}>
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
              {/* Nominal origin (0,0) */}
              <circle cx={phaseX(0)} cy={phaseY(0)} r={4.5} fill="#0f172a" />
              {/* Exact L2 robustness ellipse scaled to (s0, s1) */}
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
                  stroke="#0f172a"
                  strokeWidth={2}
                  strokeDasharray="5 3"
                />
              )}
              {/* Current live slider point */}
              <circle
                cx={phaseX(deltaLt)}
                cy={phaseY(deltaPrice)}
                r={6}
                fill="#bb0000"
                stroke="#ffffff"
                strokeWidth={2}
              />
              <text x={275} y={252} textAnchor="middle" fontSize={11} fill="#334155">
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
              <span style={{ fontSize: "0.75rem", color: "#bb0000", fontWeight: 700 }}>
                ● Live Slider (δ)
              </span>
            </FlexBox>
          </div>
        </Card>

        <Card
          header={
            <CardHeader
              titleText="1D Lead-Time Sensitivity Sweep & ε-Regret Curve"
              subtitleText="Top: action costs vs Δ lead time | Bottom: Stage E r*_ε(x) monotonicity"
            />
          }
        >
          <div className="card-body stack-md" style={{ overflowX: "auto" }}>
            <svg width={580} height={225} style={{ background: "#f8fafc", borderRadius: 8 }}>
              <line x1={58} y1={195} x2={548} y2={195} stroke="#64748b" />
              <line x1={58} y1={40} x2={58} y2={195} stroke="#64748b" />
              <text x={52} y={45} textAnchor="end" fontSize={9.5} fill="#475569">
                ${Math.round(maxC / 1000)}k
              </text>
              <text x={52} y={195} textAnchor="end" fontSize={9.5} fill="#475569">
                ${Math.round(minC / 1000)}k
              </text>
              <line
                x1={toSvgX(deltaLt)}
                y1={40}
                x2={toSvgX(deltaLt)}
                y2={195}
                stroke="#0f172a"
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
              <text x={305} y={216} textAnchor="middle" fontSize={10.5} fill="#334155">
                Δ Lead Time (days) [{minX} .. {maxX}] · dashed = live slider ({deltaLt.toFixed(1)}d)
              </text>
            </svg>

            {finiteEps.length > 0 && (
              <svg width={580} height={135} style={{ background: "#f8fafc", borderRadius: 8 }}>
                <line x1={58} y1={105} x2={548} y2={105} stroke="#64748b" />
                <line x1={58} y1={20} x2={58} y2={105} stroke="#64748b" />
                <polyline
                  fill="none"
                  stroke="#107e3e"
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
                    fill="#107e3e"
                  />
                ))}
                <text x={305} y={124} textAnchor="middle" fontSize={10.5} fill="#334155">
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
          <FlexBox alignItems="Center" style={{ gap: "0.5rem" }}>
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
          <table className="data-table">
            <thead>
              <tr>
                <th>Parameter</th>
                <th>Directional Attribution</th>
                <th>|δ*| at Boundary</th>
                <th>Imputed / Uncertain?</th>
              </tr>
            </thead>
            <tbody>
              {data.policy_decision.voi_ranking.map((v) => (
                <tr key={v.parameter_name}>
                  <td><strong>{v.parameter_name}</strong></td>
                  <td>
                    <FlexBox alignItems="Center" style={{ gap: "0.5rem" }}>
                      <div className="bar-track" style={{ width: 120 }}>
                        <div
                          className="bar-seg"
                          style={{
                            width: `${v.attribution_share * 100}%`,
                            backgroundColor: "#0a6ed1",
                          }}
                        />
                      </div>
                      <span>{(v.attribution_share * 100).toFixed(1)}%</span>
                    </FlexBox>
                  </td>
                  <td>{v.abs_delta_at_boundary.toFixed(3)}</td>
                  <td>{v.is_imputed_or_uncertain ? "Yes (High VOI)" : "No"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>
    </div>
  );
}

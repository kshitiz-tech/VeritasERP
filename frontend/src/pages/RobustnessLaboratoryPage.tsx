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

  // SVG sensitivity sweep coordinates
  const planIds = Object.keys(data.sensitivity_sweep[0]?.costs_by_plan_id ?? {});
  const allCosts = data.sensitivity_sweep.flatMap((pt) => Object.values(pt.costs_by_plan_id));
  const minC = Math.min(...allCosts, 0);
  const maxC = Math.max(...allCosts, 1);
  const minX = data.sensitivity_sweep[0]?.delta_lead_time_days ?? -8;
  const maxX = data.sensitivity_sweep[data.sensitivity_sweep.length - 1]?.delta_lead_time_days ?? 16;

  const toSvgX = (x: number) => 55 + ((x - minX) / Math.max(1e-6, maxX - minX)) * 500;
  const toSvgY = (c: number) => 200 - ((c - minC) / Math.max(1e-6, maxC - minC)) * 165;

  return (
    <div className="page-grid">
      <FlexBox alignItems="Center" justifyContent="SpaceBetween" wrap="Wrap">
        <div>
          <Title level="H3">Decision Robustness Laboratory (Stages A–F)</Title>
          <p className="muted">
            Interactive perturbations query backend exact evaluator & PWA robustness core live
          </p>
        </div>
        <FlexBox alignItems="Center" style={{ gap: "0.5rem" }}>
          <OperatingModeBadge mode={data.operating_mode} />
          <VerdictBadge verdict={data.policy_decision.verdict} />
        </FlexBox>
      </FlexBox>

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
            <div className="kpi-value">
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
              E[Regret]=${data.regret_metrics.expected_regret.toFixed(1)} | CVaR_95=$
              {data.regret_metrics.cvar_95_regret.toFixed(1)}
            </p>
          </div>
        </Card>

        <Card header={<CardHeader titleText="SimPy Nonlinear Upper Bound" subtitleText="Constructive counterexample" />}>
          <div className="card-body stack-sm">
            <div className="kpi-value">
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
            <p className="muted">Local Jacobian estimate only; not a mathematical certificate</p>
          </div>
        </Card>
      </div>

      <Card
        header={
          <CardHeader
            titleText="Interactive Perturbation Sliders (Live Backend Verification)"
            subtitleText={loading ? "Computing exact backend evaluation..." : "Synchronized with /api/v1/robustness/perturb"}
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
                (nominal {ltBound?.nominal_value ?? 0}d)
              </Label>
              <input
                type="range"
                min={ltBound?.min_delta ?? -8}
                max={ltBound?.max_delta ?? 20}
                step={ltBound?.step ?? 0.25}
                value={deltaLt}
                onChange={(e) => setDeltaLt(Number(e.target.value))}
                style={{ width: "100%" }}
              />
            </div>

            <div>
              <Label>
                Δ Backup Unit Price ({priceBound?.unit ?? "USD/unit"}):{" "}
                <strong>
                  {deltaPrice >= 0 ? "+" : ""}
                  {deltaPrice.toFixed(1)}
                </strong>{" "}
                (nominal ${priceBound?.nominal_value ?? 0})
              </Label>
              <input
                type="range"
                min={priceBound?.min_delta ?? -30}
                max={priceBound?.max_delta ?? 60}
                step={priceBound?.step ?? 1}
                value={deltaPrice}
                onChange={(e) => setDeltaPrice(Number(e.target.value))}
                style={{ width: "100%" }}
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
                Perturbation Norm ||δ|| = <strong>{pert.standardized_radius.toFixed(4)}</strong> |
                Exact r* = <strong>{pert.is_infinite_exact_radius ? "∞" : pert.exact_radius.toFixed(4)}</strong> |
                Nominal Winner: <strong>{pert.nominal_winner_id}</strong> → Perturbed Winner:{" "}
                <strong>{pert.perturbed_winner_id ?? "INFEASIBLE"}</strong> | Realized Regret:{" "}
                <strong>${pert.realized_regret.toLocaleString()}</strong>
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
        <Card header={<CardHeader titleText="Lead-Time Cost Sensitivity Sweep" subtitleText="Exact PWA cost curves across Δ lead time (days)" />}>
          <div className="card-body" style={{ overflowX: "auto" }}>
            <svg width={580} height={240} style={{ background: "#f8fafc", borderRadius: 8 }}>
              <line x1={55} y1={200} x2={555} y2={200} stroke="#64748b" />
              <line x1={55} y1={35} x2={55} y2={200} stroke="#64748b" />
              <line
                x1={toSvgX(deltaLt)}
                y1={35}
                x2={toSvgX(deltaLt)}
                y2={200}
                stroke="#0f172a"
                strokeDasharray="4 4"
              />
              {planIds.map((pid, idx) => {
                const pts = data.sensitivity_sweep
                  .map((pt) => `${toSvgX(pt.delta_lead_time_days)},${toSvgY(pt.costs_by_plan_id[pid] ?? 0)}`)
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
              <text x={305} y={228} textAnchor="middle" fontSize={11} fill="#334155">
                Δ Incumbent Lead Time (days) — dashed line = current slider ({deltaLt.toFixed(1)}d)
              </text>
            </svg>
            <FlexBox wrap="Wrap" style={{ gap: "0.5rem", marginTop: "0.5rem" }}>
              {planIds.map((pid, idx) => (
                <Tag key={pid} colorScheme={String((idx % 8) + 1)}>
                  {pid}
                </Tag>
              ))}
            </FlexBox>
          </div>
        </Card>

        <Card header={<CardHeader titleText="Stage F Selective Policy & Value of Information" />}>
          <div className="card-body stack-sm">
            <FlexBox alignItems="Center" style={{ gap: "0.5rem" }}>
              <strong>Verdict:</strong>
              <VerdictBadge verdict={data.policy_decision.verdict} />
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
                  <th>Attribution Share</th>
                  <th>|δ*| at Boundary</th>
                  <th>Imputed / Uncertain?</th>
                </tr>
              </thead>
              <tbody>
                {data.policy_decision.voi_ranking.map((v) => (
                  <tr key={v.parameter_name}>
                    <td>{v.parameter_name}</td>
                    <td>{(v.attribution_share * 100).toFixed(1)}%</td>
                    <td>{v.abs_delta_at_boundary.toFixed(3)}</td>
                    <td>{v.is_imputed_or_uncertain ? "Yes" : "No"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
      </div>
    </div>
  );
}

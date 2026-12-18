import { Card, CardHeader, FlexBox, MessageStrip, Tag, Title } from "@ui5/webcomponents-react";
import { OperatingModeBadge } from "../components/Badges";
import type { DisruptionInvestigationResponse } from "../types/veritas";

export function DisruptionInvestigationPage({ data }: { data: DisruptionInvestigationResponse }) {
  const { disruption, explanation, trace_entries, injection_signals_detected } = data;
  return (
    <div className="page-grid">
      <FlexBox alignItems="Center" justifyContent="SpaceBetween" wrap="Wrap">
        <div>
          <Title level="H3">Disruption Investigation & Grounded Trace</Title>
          <p className="muted">
            {disruption.id} ({disruption.disruption_type}) targeting {disruption.affected_entity_type}{" "}
            <strong>{disruption.affected_entity_id}</strong>
          </p>
        </div>
        <OperatingModeBadge mode={data.operating_mode} />
      </FlexBox>

      {injection_signals_detected.length > 0 && (
        <MessageStrip design="Critical">
          Prompt-injection patterns neutralized in untrusted text:{" "}
          {injection_signals_detected.join(", ")}
        </MessageStrip>
      )}

      <div className="two-col">
        <Card header={<CardHeader titleText="Executive & Counterfactual Summary" subtitleText={`LLM Used: ${explanation.used_llm ? "Yes" : "Deterministic Offline"}`} />}>
          <div className="card-body stack-sm">
            <p>{explanation.executive_summary}</p>
            <p>
              <strong>Counterfactual Boundary:</strong> {explanation.counterfactual_explanation}
            </p>
            <FlexBox wrap="Wrap" style={{ gap: "0.4rem" }}>
              {explanation.referenced_trace_ids.map((id) => (
                <Tag key={id} colorScheme="6">
                  {id}
                </Tag>
              ))}
            </FlexBox>
          </div>
        </Card>

        <Card header={<CardHeader titleText="Disruption Metadata & Uncertainty" subtitleText={`Provenance: ${disruption.provenance.source_type}`} />}>
          <div className="card-body stack-sm">
            <p>
              <strong>Sanitized Description:</strong> {disruption.description}
            </p>
            <p>
              <strong>Estimated Delay:</strong> +{disruption.estimated_delay_days} days (95% CI:{" "}
              {disruption.uncertainty.lower_95 ?? "?"} – {disruption.uncertainty.upper_95 ?? "?"} d)
            </p>
            <p>
              <strong>State Completeness Score:</strong>{" "}
              {(data.completeness_score * 100).toFixed(1)}%
            </p>
          </div>
        </Card>
      </div>

      <Card header={<CardHeader titleText="8-Role Deterministic Workflow Trace" subtitleText="Every cited number links to a verified trace_id" />}>
        <div className="card-body">
          <table className="data-table">
            <thead>
              <tr>
                <th>Trace ID</th>
                <th>Role</th>
                <th>Tool</th>
                <th>Summary</th>
                <th>Verified Metrics</th>
              </tr>
            </thead>
            <tbody>
              {trace_entries.map((t) => (
                <tr key={t.trace_id}>
                  <td>
                    <code>{t.trace_id}</code>
                  </td>
                  <td>{t.role}</td>
                  <td>
                    <code>{t.tool_name}</code>
                  </td>
                  <td>{t.summary}</td>
                  <td>
                    <code>{JSON.stringify(t.metrics)}</code>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>
    </div>
  );
}

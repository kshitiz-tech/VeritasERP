import { Card, CardHeader, FlexBox, MessageStrip, Tag, Title } from "@ui5/webcomponents-react";
import { OperatingModeBadge } from "../components/Badges";
import type { AuditExplorerResponse } from "../types/veritas";

export function AuditExplorerPage({ data }: { data: AuditExplorerResponse }) {
  return (
    <div className="page-grid">
      <FlexBox alignItems="Center" justifyContent="SpaceBetween" wrap="Wrap">
        <div>
          <Title level="H3">Tamper-Evident Audit Explorer</Title>
          <p className="muted">Append-only SHA-256 hash-linked governance & pipeline events</p>
        </div>
        <OperatingModeBadge mode={data.operating_mode} />
      </FlexBox>

      <MessageStrip
        design={data.verification.is_valid ? "Positive" : "Negative"}
        hideCloseButton
      >
        Hash Chain Verification:{" "}
        <strong>{data.verification.is_valid ? "VALID" : "TAMPER DETECTED"}</strong> (
        {data.verification.verified_events} / {data.verification.total_events} events verified)
      </MessageStrip>

      <Card header={<CardHeader titleText="Immutable Audit Log" />}>
        <div className="card-body" style={{ overflowX: "auto" }}>
          <table className="data-table">
            <thead>
              <tr>
                <th>Seq</th>
                <th>Event Type</th>
                <th>Actor</th>
                <th>Entity</th>
                <th>Payload Hash (SHA-256)</th>
                <th>Prev Hash</th>
                <th>Payload</th>
              </tr>
            </thead>
            <tbody>
              {data.events.map((ev) => (
                <tr key={ev.id}>
                  <td>{ev.sequence_number}</td>
                  <td>
                    <Tag colorScheme="6">{ev.event_type}</Tag>
                  </td>
                  <td>{ev.actor}</td>
                  <td>
                    {ev.entity_type}:{ev.entity_id}
                  </td>
                  <td>
                    <code>{ev.payload_hash.slice(0, 14)}…</code>
                  </td>
                  <td>
                    <code>{ev.prev_hash === "GENESIS" ? "GENESIS" : `${ev.prev_hash.slice(0, 14)}…`}</code>
                  </td>
                  <td>
                    <code>{JSON.stringify(ev.payload)}</code>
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

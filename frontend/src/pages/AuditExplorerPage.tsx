import { useState } from "react";
import { Card, CardHeader, FlexBox, MessageStrip, Tag, Title } from "@ui5/webcomponents-react";
import { OperatingModeBadge } from "../components/Badges";
import type { AuditEvent, AuditExplorerResponse } from "../types/veritas";

export function AuditExplorerPage({ data }: { data: AuditExplorerResponse }) {
  const [selected, setSelected] = useState<AuditEvent | null>(
    data.events[data.events.length - 1] ?? null,
  );

  return (
    <div className="page-grid">
      <div className="page-hero">
        <div>
          <Title level="H3">Tamper-Evident Audit Explorer</Title>
          <p className="muted">
            Append-only SHA-256 hash-linked governance & pipeline events (click any row to inspect)
          </p>
        </div>
        <OperatingModeBadge mode={data.operating_mode} />
      </div>

      <MessageStrip
        design={data.verification.is_valid ? "Positive" : "Negative"}
        hideCloseButton
      >
        Hash Chain Verification:{" "}
        <strong>{data.verification.is_valid ? "VALID" : "TAMPER DETECTED"}</strong> (
        {data.verification.verified_events} / {data.verification.total_events} events verified)
      </MessageStrip>

      <div className="two-col">
        <Card header={<CardHeader titleText="Immutable Audit Ledger" />}>
          <div className="card-body" style={{ overflowX: "auto" }}>
            <table className="data-table">
              <thead>
                <tr>
                  <th>Seq</th>
                  <th>Event Type</th>
                  <th>Actor</th>
                  <th>Entity</th>
                  <th>Payload Hash</th>
                </tr>
              </thead>
              <tbody>
                {data.events.map((ev) => (
                  <tr
                    key={ev.id}
                    style={{
                      cursor: "pointer",
                      background: selected?.id === ev.id ? "#eaf3fc" : undefined,
                    }}
                    onClick={() => setSelected(ev)}
                  >
                    <td>{ev.sequence_number}</td>
                    <td>
                      <Tag colorScheme="6">{ev.event_type}</Tag>
                    </td>
                    <td>{ev.actor}</td>
                    <td>
                      {ev.entity_type}:{ev.entity_id}
                    </td>
                    <td className="mono">{ev.payload_hash.slice(0, 14)}…</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>

        <Card
          header={
            <CardHeader
              titleText={selected ? `Event ${selected.id} (Seq #${selected.sequence_number})` : "Event Inspector"}
              subtitleText={selected ? selected.event_type : "Select an audit row"}
            />
          }
        >
          <div className="card-body stack-sm">
            {selected ? (
              <>
                <p className="mono">
                  <strong>prev_hash:</strong> {selected.prev_hash}
                </p>
                <p className="mono">
                  <strong>payload_hash:</strong> {selected.payload_hash}
                </p>
                <FlexBox wrap="Wrap" style={{ gap: "0.4rem" }}>
                  <Tag colorScheme="7">Actor: {selected.actor}</Tag>
                  <Tag colorScheme="8">{selected.timestamp}</Tag>
                </FlexBox>
                <div className="code-box">{JSON.stringify(selected.payload, null, 2)}</div>
              </>
            ) : (
              <p className="muted">No audit events recorded.</p>
            )}
          </div>
        </Card>
      </div>
    </div>
  );
}

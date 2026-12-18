import { useState } from "react";
import {
  Card,
  CardHeader,
  FlexBox,
  MessageStrip,
  ObjectStatus,
  Table,
  TableCell,
  TableHeaderCell,
  TableHeaderRow,
  TableRow,
} from "@ui5/webcomponents-react";
import { FioriObjectHeader } from "../components/Badges";
import type { AuditEvent, AuditExplorerResponse } from "../types/veritas";

export function AuditExplorerPage({ data }: { data: AuditExplorerResponse }) {
  const [selected, setSelected] = useState<AuditEvent | null>(
    data.events[data.events.length - 1] ?? null,
  );

  return (
    <div className="page-grid">
      <FioriObjectHeader
        section="Audit & Compliance Log"
        title="Tamper-Evident SHA-256 Governance Ledger"
        subtitle="Append-only cryptographic hash chain linking disruption, optimization, robustness, approval, and execution"
        mode={data.operating_mode}
        attributes={[
          { label: "Total Events", value: String(data.verification.total_events) },
          { label: "Verified Events", value: String(data.verification.verified_events) },
          { label: "Chain Integrity", value: data.verification.is_valid ? "VERIFIED" : "BROKEN" },
        ]}
      />

      <MessageStrip
        design={data.verification.is_valid ? "Positive" : "Negative"}
        hideCloseButton
      >
        SHA-256 Hash Chain Verification:{" "}
        <strong>{data.verification.is_valid ? "VALID" : "TAMPER DETECTED"}</strong> (
        {data.verification.verified_events} / {data.verification.total_events} events verified)
      </MessageStrip>

      <div className="two-col">
        <Card header={<CardHeader titleText="Immutable Audit Events" subtitleText="Click any row to inspect cryptographic hashes and canonical JSON payload" />}>
          <div className="card-body" style={{ overflowX: "auto" }}>
            <Table
              alternateRowColors
              headerRow={
                <TableHeaderRow sticky>
                  <TableHeaderCell>Seq</TableHeaderCell>
                  <TableHeaderCell>Event Type</TableHeaderCell>
                  <TableHeaderCell>Actor</TableHeaderCell>
                  <TableHeaderCell>Entity</TableHeaderCell>
                  <TableHeaderCell>Payload Hash</TableHeaderCell>
                </TableHeaderRow>
              }
            >
              {data.events.map((ev) => (
                <TableRow
                  key={ev.id}
                  interactive
                  navigated={selected?.id === ev.id}
                  onClick={() => setSelected(ev)}
                >
                  <TableCell>{ev.sequence_number}</TableCell>
                  <TableCell>
                    <ObjectStatus state="Information">{ev.event_type}</ObjectStatus>
                  </TableCell>
                  <TableCell>{ev.actor}</TableCell>
                  <TableCell>{ev.entity_type}:{ev.entity_id}</TableCell>
                  <TableCell><span className="mono">{ev.payload_hash.slice(0, 14)}…</span></TableCell>
                </TableRow>
              ))}
            </Table>
          </div>
        </Card>

        <Card
          header={
            <CardHeader
              titleText={selected ? `Event ${selected.id} (Seq #${selected.sequence_number})` : "Event Inspector"}
              subtitleText={selected ? selected.event_type : "Select an audit event"}
            />
          }
        >
          <div className="card-body stack-sm">
            {selected ? (
              <>
                <p className="mono"><strong>prev_hash:</strong> {selected.prev_hash}</p>
                <p className="mono"><strong>payload_hash:</strong> {selected.payload_hash}</p>
                <FlexBox wrap="Wrap" style={{ gap: "0.5rem" }}>
                  <ObjectStatus state="Information">Actor: {selected.actor}</ObjectStatus>
                  <ObjectStatus state="Positive">{selected.timestamp}</ObjectStatus>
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

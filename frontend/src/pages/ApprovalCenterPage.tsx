import { useState } from "react";
import {
  Button,
  Card,
  CardHeader,
  FlexBox,
  IllustratedMessage,
  Input,
  Label,
  MessageStrip,
  ObjectStatus,
  Option,
  Select,
  Table,
  TableCell,
  TableHeaderCell,
  TableHeaderRow,
  TableRow,
} from "@ui5/webcomponents-react";
import { veritasApi } from "../api/client";
import { FioriObjectHeader } from "../components/Badges";
import type { ApprovalsStateResponse, UserRole } from "../types/veritas";

interface Props {
  data: ApprovalsStateResponse;
  onUpdated: (next: ApprovalsStateResponse) => void;
}

export function ApprovalCenterPage({ data, onUpdated }: Props) {
  const [approverId, setApproverId] = useState("director-01");
  const [approverRole, setApproverRole] = useState<UserRole>("PLANT_DIRECTOR");
  const [note, setNote] = useState("Verified deterministic optimization, CRN, and robustness margin");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const handleResolve = async (approvalId: string, approved: boolean) => {
    setBusy(true);
    setError(null);
    try {
      const updated = await veritasApi.resolveApproval(approvalId, {
        approver_id: approverId,
        approver_role: approverRole,
        approved,
        note,
        execute_if_approved: approved,
        idempotency_key: `UI-${approvalId}-${Date.now()}`,
      });
      onUpdated(updated);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Approval action failed");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="page-grid">
      <FioriObjectHeader
        section="Workflow Inbox & Approvals"
        title="SAP Fiori Governance Inbox & Execution Gate"
        subtitle="Role-based approval authority, mandatory pre-execution dry-run simulation, and idempotency keys"
        mode={data.operating_mode}
        attributes={[
          { label: "Live SAP Writes", value: data.veritas_allow_sap_writes ? "AUTHORIZED" : "DISABLED (Read-Only Default)" },
          { label: "Pending Requests", value: String(data.approvals.filter((a) => a.status === "PENDING_APPROVAL").length) },
          { label: "Executed Actions", value: String(data.execution_outcomes.length) },
        ]}
      />

      {error && <MessageStrip design="Negative">{error}</MessageStrip>}

      <Card
        header={
          <CardHeader
            titleText="Operator Identity & RBAC Context"
            subtitleText="Try switching to VIEWER or ANALYST to verify deterministic HTTP 403 RBAC blocking"
          />
        }
      >
        <div className="card-body form-grid">
          <div>
            <Label showColon>Approver User ID</Label>
            <Input
              value={approverId}
              onInput={(e) => setApproverId(e.target.value)}
              style={{ width: "100%" }}
            />
          </div>
          <div>
            <Label showColon>SAP RBAC Role</Label>
            <Select
              style={{ width: "100%" }}
              onChange={(e) => {
                const val = e.detail.selectedOption?.dataset.value as UserRole | undefined;
                if (val) setApproverRole(val);
              }}
            >
              <Option data-value="PLANT_DIRECTOR" selected={approverRole === "PLANT_DIRECTOR"}>
                PLANT_DIRECTOR (Full Approval + Execution)
              </Option>
              <Option
                data-value="PROCUREMENT_MANAGER"
                selected={approverRole === "PROCUREMENT_MANAGER"}
              >
                PROCUREMENT_MANAGER (Low-Exposure Approval)
              </Option>
              <Option data-value="ANALYST" selected={approverRole === "ANALYST"}>
                ANALYST (Cannot Approve)
              </Option>
              <Option data-value="VIEWER" selected={approverRole === "VIEWER"}>
                VIEWER (Read-Only)
              </Option>
            </Select>
          </div>
          <div style={{ gridColumn: "1 / -1" }}>
            <Label showColon>Decision Rationale / Audit Comment</Label>
            <Input value={note} onInput={(e) => setNote(e.target.value)} style={{ width: "100%" }} />
          </div>
        </div>
      </Card>

      {data.approvals.map((ap) => (
        <Card
          key={ap.id}
          header={
            <CardHeader
              titleText={`Approval ${ap.id} · Decision ${ap.decision_id}`}
              subtitleText={`Required Role: ${ap.required_role} · Exposure: $${ap.financial_exposure.amount.toLocaleString()} ${ap.financial_exposure.currency}`}
            />
          }
        >
          <div className="card-body stack-sm">
            <FlexBox alignItems="Center" style={{ gap: "0.75rem" }}>
              <ObjectStatus
                state={
                  ap.status === "APPROVED"
                    ? "Positive"
                    : ap.status === "REJECTED"
                      ? "Negative"
                      : "Critical"
                }
                showDefaultIcon
              >
                {ap.status}
              </ObjectStatus>
              <span className="muted">Requested by: {ap.requested_by}</span>
            </FlexBox>
            <p>{ap.rationale}</p>
            {ap.status === "PENDING_APPROVAL" ? (
              <FlexBox style={{ gap: "0.75rem" }}>
                <Button
                  design="Positive"
                  icon="accept"
                  disabled={busy}
                  onClick={() => handleResolve(ap.id, true)}
                >
                  Approve & Execute (Simulated)
                </Button>
                <Button
                  design="Negative"
                  icon="decline"
                  disabled={busy}
                  onClick={() => handleResolve(ap.id, false)}
                >
                  Reject
                </Button>
              </FlexBox>
            ) : (
              <p className="muted">
                Resolved by <strong>{ap.decided_by}</strong> — {ap.decision_note}
              </p>
            )}
          </div>
        </Card>
      ))}

      <div className="two-col">
        <Card header={<CardHeader titleText="Execution Outcomes" subtitleText="Recorded post-dry-run idempotent executions" />}>
          <div className="card-body">
            {data.execution_outcomes.length === 0 ? (
              <IllustratedMessage
                name="NoEntries"
                titleText="No Actions Executed Yet"
                subtitleText="Approve a pending workflow request above to trigger dry-run and simulated execution."
              />
            ) : (
              <Table
                alternateRowColors
                headerRow={
                  <TableHeaderRow sticky>
                    <TableHeaderCell>Action ID</TableHeaderCell>
                    <TableHeaderCell>Mode</TableHeaderCell>
                    <TableHeaderCell>Dry-Run</TableHeaderCell>
                    <TableHeaderCell>Idempotency Key</TableHeaderCell>
                    <TableHeaderCell>Status</TableHeaderCell>
                  </TableHeaderRow>
                }
              >
                {data.execution_outcomes.map((ex) => (
                  <TableRow key={ex.idempotency_key}>
                    <TableCell><strong>{ex.action_id}</strong></TableCell>
                    <TableCell>
                      <ObjectStatus state="Information">{ex.execution_mode}</ObjectStatus>
                    </TableCell>
                    <TableCell>{ex.dry_run_passed ? "Passed" : "Failed"}</TableCell>
                    <TableCell><span className="mono">{ex.idempotency_key}</span></TableCell>
                    <TableCell>{ex.provider_response.status ?? "OK"}</TableCell>
                  </TableRow>
                ))}
              </Table>
            )}
          </div>
        </Card>

        <Card
          header={
            <CardHeader
              titleText="Post-Hoc Realized Outcome (Simulator Evaluator Harness)"
              subtitleText="Evaluated against hidden LatentGroundTruthState strictly after execution"
            />
          }
        >
          <div className="card-body">
            {data.post_hoc_realized ? (
              <div className="stack-sm">
                <MessageStrip design="Information" hideCloseButton>
                  Agents saw noisy ObservableERPState only; this post-hoc evaluator checks realized
                  impact under hidden LatentGroundTruthState.
                </MessageStrip>
                <p><strong>Action:</strong> {data.post_hoc_realized.selected_action_id}</p>
                <p><strong>Realized Cost:</strong> ${data.post_hoc_realized.realized_cost.toLocaleString()}</p>
                <p>
                  <strong>Realized Completion / Delay:</strong>{" "}
                  {data.post_hoc_realized.realized_completion_days}d /{" "}
                  {data.post_hoc_realized.realized_delay_days}d
                </p>
                <ObjectStatus
                  state={data.post_hoc_realized.realized_feasibility === "FEASIBLE" ? "Positive" : "Negative"}
                  showDefaultIcon
                >
                  {data.post_hoc_realized.realized_feasibility}
                </ObjectStatus>
              </div>
            ) : (
              <IllustratedMessage
                name="BeforeSearch"
                titleText="Awaiting Execution"
                subtitleText="Realized latent-state evaluation appears after simulated action execution."
              />
            )}
          </div>
        </Card>
      </div>
    </div>
  );
}

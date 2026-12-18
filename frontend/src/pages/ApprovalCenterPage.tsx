import { useState } from "react";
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
import { OperatingModeBadge } from "../components/Badges";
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
      <div className="page-hero">
        <div>
          <Title level="H3">Human-in-the-Loop Approval & Execution Gate</Title>
          <p className="muted">
            Live SAP Writes:{" "}
            <strong>
              {data.veritas_allow_sap_writes ? "AUTHORIZED" : "DISABLED (Read-Only Default)"}
            </strong>{" "}
            · Mandatory deterministic dry-run + idempotency key enforced
          </p>
        </div>
        <OperatingModeBadge mode={data.operating_mode} />
      </div>

      {error && <MessageStrip design="Negative">{error}</MessageStrip>}

      <Card
        header={
          <CardHeader
            titleText="Operator Identity & RBAC Context"
            subtitleText="Try switching to VIEWER or ANALYST to verify HTTP 403 RBAC enforcement"
          />
        }
      >
        <div className="card-body form-grid">
          <div>
            <Label>Approver ID</Label>
            <Input
              value={approverId}
              onInput={(e) => setApproverId(e.target.value)}
              style={{ width: "100%" }}
            />
          </div>
          <div>
            <Label>RBAC Role</Label>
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
            <Label>Approval Rationale / Note</Label>
            <Input value={note} onInput={(e) => setNote(e.target.value)} style={{ width: "100%" }} />
          </div>
        </div>
      </Card>

      {data.approvals.map((ap) => (
        <Card
          key={ap.id}
          header={
            <CardHeader
              titleText={`Approval ${ap.id} — Decision ${ap.decision_id}`}
              subtitleText={`Required Role: ${ap.required_role} | Exposure: $${ap.financial_exposure.amount.toLocaleString()} ${ap.financial_exposure.currency}`}
            />
          }
        >
          <div className="card-body stack-sm">
            <FlexBox alignItems="Center" style={{ gap: "0.5rem" }}>
              <Tag colorScheme={ap.status === "APPROVED" ? "8" : ap.status === "REJECTED" ? "2" : "1"}>
                {ap.status}
              </Tag>
              <span className="muted">Requested by: {ap.requested_by}</span>
            </FlexBox>
            <p>{ap.rationale}</p>
            {ap.status === "PENDING_APPROVAL" ? (
              <FlexBox style={{ gap: "0.75rem" }}>
                <Button design="Positive" disabled={busy} onClick={() => handleResolve(ap.id, true)}>
                  Approve & Execute (Simulated)
                </Button>
                <Button design="Negative" disabled={busy} onClick={() => handleResolve(ap.id, false)}>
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
              <p className="muted">No actions executed yet. Approve a pending request above.</p>
            ) : (
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Action ID</th>
                    <th>Execution Mode</th>
                    <th>Dry-Run Passed</th>
                    <th>Idempotency Key</th>
                    <th>Status</th>
                  </tr>
                </thead>
                <tbody>
                  {data.execution_outcomes.map((ex) => (
                    <tr key={ex.idempotency_key}>
                      <td>{ex.action_id}</td>
                      <td>
                        <Tag colorScheme="7">{ex.execution_mode}</Tag>
                      </td>
                      <td>{ex.dry_run_passed ? "Yes" : "No"}</td>
                      <td className="mono">{ex.idempotency_key}</td>
                      <td>{ex.provider_response.status ?? "OK"}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </div>
        </Card>

        <Card
          header={
            <CardHeader
              titleText="Post-Hoc Realized Outcome (Simulator Evaluator Only)"
              subtitleText="Evaluated against hidden LatentGroundTruthState strictly after execution"
            />
          }
        >
          <div className="card-body">
            {data.post_hoc_realized ? (
              <div className="stack-sm">
                <MessageStrip design="Information" hideCloseButton>
                  Demonstrates observation-noise gap: agents saw noisy ObservableERPState, while
                  evaluator scores under hidden LatentGroundTruthState.
                </MessageStrip>
                <p>
                  <strong>Action:</strong> {data.post_hoc_realized.selected_action_id}
                </p>
                <p>
                  <strong>Realized Cost:</strong> $
                  {data.post_hoc_realized.realized_cost.toLocaleString()}
                </p>
                <p>
                  <strong>Realized Completion / Delay:</strong>{" "}
                  {data.post_hoc_realized.realized_completion_days}d /{" "}
                  {data.post_hoc_realized.realized_delay_days}d
                </p>
                <p>
                  <strong>Realized Feasibility:</strong>{" "}
                  <Tag
                    colorScheme={
                      data.post_hoc_realized.realized_feasibility === "FEASIBLE" ? "8" : "2"
                    }
                  >
                    {data.post_hoc_realized.realized_feasibility}
                  </Tag>
                </p>
              </div>
            ) : (
              <p className="muted">
                Execute an approved action to compare predicted vs. latent realized outcomes.
              </p>
            )}
          </div>
        </Card>
      </div>
    </div>
  );
}

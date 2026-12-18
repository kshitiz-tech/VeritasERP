"""Governance service enforcing approvals, pre-execution dry runs, and idempotency."""

from datetime import datetime, timedelta

from pydantic import Field

from backend.core.exceptions import GovernanceViolationError
from backend.domain.common import (
    ApprovalStatus,
    ExecutionMode,
    MoneyAmount,
    OperatingMode,
    VeritasModel,
    utc_now,
)
from backend.domain.decisions import ApprovalRequest, BusinessAction, Decision
from backend.governance.audit import AuditTrailManager
from backend.governance.security import ActorContext, Permission, RBACPolicy
from backend.integrations.base import ERPDataProvider


class ExecutionOutcome(VeritasModel):
    """Result of governance-gated action execution."""

    action_id: str
    execution_mode: ExecutionMode
    operating_mode: OperatingMode
    idempotency_key: str
    dry_run_passed: bool
    provider_response: dict[str, str]
    executed_at: datetime = Field(default_factory=utc_now)


class GovernanceService:
    """Enforces AGENTS.md Section 3: read-only default, RBAC, approval, dry-run, idempotency."""

    def __init__(self, *, rbac: RBACPolicy | None = None) -> None:
        self._rbac = rbac if rbac is not None else RBACPolicy()
        self._executed_outcomes: dict[str, ExecutionOutcome] = {}

    def create_approval_request(
        self,
        decision: Decision,
        *,
        requester: ActorContext,
        rationale: str,
        expires_in_hours: int = 24,
        audit_trail: AuditTrailManager | None = None,
        now: datetime | None = None,
    ) -> ApprovalRequest:
        """Create a PENDING_APPROVAL request with exposure-based required role."""
        self._rbac.require_operating_mode(requester, decision.operating_mode)
        self._rbac.require_permission(requester, Permission.REQUEST_APPROVAL)
        exposure = decision.optimal_cost.amount if decision.optimal_cost is not None else 0.0
        currency = decision.optimal_cost.currency if decision.optimal_cost is not None else "USD"
        req_role = self._rbac.required_approver_role(
            financial_exposure=exposure,
            operating_mode=decision.operating_mode,
        )
        created = now or utc_now()
        request = ApprovalRequest(
            id=f"APR-{decision.id}",
            decision_id=decision.id,
            required_role=req_role.value,
            requested_by=requester.actor_id,
            status=ApprovalStatus.PENDING_APPROVAL,
            rationale=rationale[:512],
            financial_exposure=MoneyAmount(amount=exposure, currency=currency),
            created_at=created,
            expires_at=created + timedelta(hours=expires_in_hours),
        )
        if audit_trail is not None:
            audit_trail.record(
                event_type="APPROVAL_REQUESTED",
                actor=requester.actor_id,
                operating_mode=decision.operating_mode,
                entity_type="ApprovalRequest",
                entity_id=request.id,
                payload={
                    "decision_id": decision.id,
                    "required_role": request.required_role,
                    "financial_exposure": exposure,
                },
            )
        return request

    def resolve_approval_request(
        self,
        request: ApprovalRequest,
        *,
        approver: ActorContext,
        operating_mode: OperatingMode,
        approved: bool,
        note: str = "",
        audit_trail: AuditTrailManager | None = None,
        now: datetime | None = None,
    ) -> ApprovalRequest:
        """Approve or reject a pending ApprovalRequest after RBAC and expiration checks."""
        current_time = now or utc_now()
        if request.status != ApprovalStatus.PENDING_APPROVAL:
            raise GovernanceViolationError(
                f"ApprovalRequest '{request.id}' is already finalized ({request.status.value})"
            )
        if current_time > request.expires_at:
            raise GovernanceViolationError(
                f"ApprovalRequest '{request.id}' expired at {request.expires_at.isoformat()}"
            )
        self._rbac.check_approval_authority(
            approver,
            required_role=request.required_role,
            financial_exposure=request.financial_exposure.amount,
            operating_mode=operating_mode,
        )
        if approver.actor_id == request.requested_by and operating_mode == OperatingMode.SAP_LIVE:
            raise GovernanceViolationError(
                "Segregation of duties forbids self-approval in SAP_LIVE mode"
            )

        new_status = ApprovalStatus.APPROVED if approved else ApprovalStatus.REJECTED
        resolved = request.model_copy(
            update={
                "status": new_status,
                "decided_by": approver.actor_id,
                "decided_at": current_time,
                "decision_note": note[:512] if note else None,
            }
        )
        if audit_trail is not None:
            audit_trail.record(
                event_type="APPROVAL_RESOLVED",
                actor=approver.actor_id,
                operating_mode=operating_mode,
                entity_type="ApprovalRequest",
                entity_id=resolved.id,
                payload={
                    "status": resolved.status.value,
                    "decision_id": resolved.decision_id,
                    "note": note[:200],
                },
            )
        return resolved

    async def authorize_and_execute(
        self,
        provider: ERPDataProvider,
        action: BusinessAction,
        *,
        actor: ActorContext,
        approval: ApprovalRequest | None,
        idempotency_key: str,
        dry_run: bool = True,
        allow_live_writes: bool = False,
        audit_trail: AuditTrailManager | None = None,
        now: datetime | None = None,
    ) -> ExecutionOutcome:
        """Execute an action only after RBAC, deterministic dry-run, approval, and idempotency."""
        mode = provider.operating_mode
        self._rbac.require_operating_mode(actor, mode)
        if not idempotency_key.strip():
            raise GovernanceViolationError("Non-empty idempotency_key is required")

        # Idempotent replay guard
        if not dry_run and idempotency_key in self._executed_outcomes:
            return self._executed_outcomes[idempotency_key]

        # Mandatory pre-execution deterministic dry-run check
        dry_resp = await provider.execute_action(action, dry_run=True)
        if audit_trail is not None:
            audit_trail.record(
                event_type="PRE_EXECUTION_DRY_RUN",
                actor=actor.actor_id,
                operating_mode=mode,
                entity_type="BusinessAction",
                entity_id=action.id,
                payload={"idempotency_key": idempotency_key, "dry_run_response": dry_resp},
            )

        if dry_run:
            return ExecutionOutcome(
                action_id=action.id,
                execution_mode=ExecutionMode.DRY_RUN,
                operating_mode=mode,
                idempotency_key=idempotency_key,
                dry_run_passed=True,
                provider_response=dry_resp,
            )

        if mode == OperatingMode.SAP_SANDBOX or mode == OperatingMode.PUBLIC_DATASET:
            raise GovernanceViolationError(
                f"Mutating execution is strictly forbidden in {mode.value} mode"
            )
        if mode == OperatingMode.SAP_LIVE:
            self._rbac.require_permission(actor, Permission.EXECUTE_LIVE)
            if not allow_live_writes:
                raise GovernanceViolationError(
                    "Live SAP execution blocked: VERITAS_ALLOW_SAP_WRITES is false"
                )
        else:
            self._rbac.require_permission(actor, Permission.EXECUTE_SIMULATED)

        current_time = now or utc_now()
        if approval is None or approval.status != ApprovalStatus.APPROVED:
            raise GovernanceViolationError(
                "Consequential execution requires an APPROVED ApprovalRequest"
            )
        if current_time > approval.expires_at:
            raise GovernanceViolationError("ApprovalRequest is expired")

        resp = await provider.execute_action(
            action,
            approval=approval,
            idempotency_key=idempotency_key,
            dry_run=False,
        )
        exec_mode = (
            ExecutionMode.LIVE_AUTHORIZED
            if mode == OperatingMode.SAP_LIVE
            else ExecutionMode.SIMULATED
        )
        outcome = ExecutionOutcome(
            action_id=action.id,
            execution_mode=exec_mode,
            operating_mode=mode,
            idempotency_key=idempotency_key,
            dry_run_passed=True,
            provider_response=resp,
            executed_at=current_time,
        )
        self._executed_outcomes[idempotency_key] = outcome

        if audit_trail is not None:
            audit_trail.record(
                event_type="ACTION_EXECUTED",
                actor=actor.actor_id,
                operating_mode=mode,
                entity_type="BusinessAction",
                entity_id=action.id,
                payload={
                    "execution_mode": exec_mode.value,
                    "approval_id": approval.id,
                    "idempotency_key": idempotency_key,
                    "provider_response": resp,
                },
            )
        return outcome

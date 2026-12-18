"""Tamper-evident append-only SHA-256 hash-chained audit trail manager."""

import hashlib
import json
from collections.abc import Sequence
from datetime import datetime
from typing import Any

from sqlalchemy.orm import Session

from backend.domain.common import OperatingMode, VeritasModel, utc_now
from backend.domain.decisions import AuditEvent
from backend.governance.security import redact_dict_for_llm
from backend.persistence.models import AuditEventORM


class AuditChainVerificationResult(VeritasModel):
    """Result of verifying sequential SHA-256 hash linkage across audit events."""

    is_valid: bool
    total_events: int
    verified_events: int
    broken_sequence_number: int | None = None
    failure_reason: str | None = None


def _compute_event_hash(
    *,
    sequence_number: int,
    event_type: str,
    actor: str,
    operating_mode: OperatingMode,
    entity_type: str,
    entity_id: str,
    payload: dict[str, Any],
    prev_hash: str,
) -> str:
    canonical = json.dumps(
        {
            "sequence_number": sequence_number,
            "event_type": event_type,
            "actor": actor,
            "operating_mode": operating_mode.value,
            "entity_type": entity_type,
            "entity_id": entity_id,
            "payload": payload,
            "prev_hash": prev_hash,
        },
        sort_keys=True,
        separators=(",", ":"),
        default=str,
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


class AuditTrailManager:
    """Append-only hash-chained AuditEvent recorder and verifier."""

    def __init__(self, *, genesis_hash: str = "GENESIS") -> None:
        self._genesis_hash = genesis_hash
        self._events: list[AuditEvent] = []

    @property
    def events(self) -> tuple[AuditEvent, ...]:
        """Return immutable snapshot of recorded audit events."""
        return tuple(self._events)

    def record(
        self,
        *,
        event_type: str,
        actor: str,
        operating_mode: OperatingMode,
        entity_type: str,
        entity_id: str,
        payload: dict[str, Any] | None = None,
        timestamp: datetime | None = None,
    ) -> AuditEvent:
        """Append a tamper-evident hash-chained AuditEvent with secret redaction."""
        seq = len(self._events)
        prev_hash = self._events[-1].payload_hash if self._events else self._genesis_hash
        clean_payload = redact_dict_for_llm(payload or {}, redact_pricing=False)
        digest = _compute_event_hash(
            sequence_number=seq,
            event_type=event_type,
            actor=actor,
            operating_mode=operating_mode,
            entity_type=entity_type,
            entity_id=entity_id,
            payload=clean_payload,
            prev_hash=prev_hash,
        )
        event = AuditEvent(
            id=f"AUD-{seq + 1:06d}",
            sequence_number=seq,
            event_type=event_type,
            actor=actor,
            operating_mode=operating_mode,
            entity_type=entity_type,
            entity_id=entity_id,
            payload=clean_payload,
            payload_hash=digest,
            prev_hash=prev_hash,
            timestamp=timestamp or utc_now(),
        )
        self._events.append(event)
        return event

    @classmethod
    def verify_chain(
        cls,
        events: Sequence[AuditEvent],
        *,
        genesis_hash: str = "GENESIS",
    ) -> AuditChainVerificationResult:
        """Verify sequential numbering, prev_hash continuity, and SHA-256 payload hashes."""
        expected_prev = genesis_hash
        for expected_seq, ev in enumerate(events):
            if ev.sequence_number != expected_seq:
                return AuditChainVerificationResult(
                    is_valid=False,
                    total_events=len(events),
                    verified_events=expected_seq,
                    broken_sequence_number=ev.sequence_number,
                    failure_reason=(
                        f"Expected sequence_number={expected_seq}, got {ev.sequence_number}"
                    ),
                )
            if ev.prev_hash != expected_prev:
                return AuditChainVerificationResult(
                    is_valid=False,
                    total_events=len(events),
                    verified_events=expected_seq,
                    broken_sequence_number=ev.sequence_number,
                    failure_reason="prev_hash mismatch (broken audit chain)",
                )
            expected_hash = _compute_event_hash(
                sequence_number=ev.sequence_number,
                event_type=ev.event_type,
                actor=ev.actor,
                operating_mode=ev.operating_mode,
                entity_type=ev.entity_type,
                entity_id=ev.entity_id,
                payload=ev.payload,
                prev_hash=ev.prev_hash,
            )
            if ev.payload_hash != expected_hash:
                return AuditChainVerificationResult(
                    is_valid=False,
                    total_events=len(events),
                    verified_events=expected_seq,
                    broken_sequence_number=ev.sequence_number,
                    failure_reason="payload_hash mismatch (tampered audit event)",
                )
            expected_prev = ev.payload_hash

        return AuditChainVerificationResult(
            is_valid=True,
            total_events=len(events),
            verified_events=len(events),
        )

    def persist_to_session(self, session: Session) -> int:
        """Persist any unpersisted audit events into SQLAlchemy AuditEventORM rows."""
        inserted = 0
        for ev in self._events:
            if session.get(AuditEventORM, ev.id) is not None:
                continue
            session.add(
                AuditEventORM(
                    id=ev.id,
                    sequence_number=ev.sequence_number,
                    event_type=ev.event_type,
                    actor=ev.actor,
                    operating_mode=ev.operating_mode.value,
                    entity_type=ev.entity_type,
                    entity_id=ev.entity_id,
                    payload=ev.payload,
                    payload_hash=ev.payload_hash,
                    prev_hash=ev.prev_hash,
                    timestamp=ev.timestamp,
                )
            )
            inserted += 1
        return inserted

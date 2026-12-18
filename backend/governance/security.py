"""RBAC policies, untrusted-input sanitization, and secret/pricing redaction."""

import re
from enum import StrEnum
from typing import Any

from pydantic import Field

from backend.core.exceptions import GovernanceViolationError
from backend.domain.common import OperatingMode, VeritasModel


class UserRole(StrEnum):
    """Enterprise RBAC roles for VeritasERP."""

    VIEWER = "VIEWER"
    ANALYST = "ANALYST"
    PROCUREMENT_MANAGER = "PROCUREMENT_MANAGER"
    PLANT_DIRECTOR = "PLANT_DIRECTOR"
    ADMIN = "ADMIN"


class Permission(StrEnum):
    """Granular governance permissions enforced deterministically."""

    READ_STATE = "READ_STATE"
    RUN_ANALYSIS = "RUN_ANALYSIS"
    REQUEST_APPROVAL = "REQUEST_APPROVAL"
    APPROVE_LOW_EXPOSURE = "APPROVE_LOW_EXPOSURE"
    APPROVE_HIGH_EXPOSURE = "APPROVE_HIGH_EXPOSURE"
    EXECUTE_SIMULATED = "EXECUTE_SIMULATED"
    EXECUTE_LIVE = "EXECUTE_LIVE"


_ROLE_PERMISSIONS: dict[UserRole, frozenset[Permission]] = {
    UserRole.VIEWER: frozenset({Permission.READ_STATE}),
    UserRole.ANALYST: frozenset(
        {
            Permission.READ_STATE,
            Permission.RUN_ANALYSIS,
            Permission.REQUEST_APPROVAL,
        }
    ),
    UserRole.PROCUREMENT_MANAGER: frozenset(
        {
            Permission.READ_STATE,
            Permission.RUN_ANALYSIS,
            Permission.REQUEST_APPROVAL,
            Permission.APPROVE_LOW_EXPOSURE,
            Permission.EXECUTE_SIMULATED,
        }
    ),
    UserRole.PLANT_DIRECTOR: frozenset(
        {
            Permission.READ_STATE,
            Permission.RUN_ANALYSIS,
            Permission.REQUEST_APPROVAL,
            Permission.APPROVE_LOW_EXPOSURE,
            Permission.APPROVE_HIGH_EXPOSURE,
            Permission.EXECUTE_SIMULATED,
            Permission.EXECUTE_LIVE,
        }
    ),
    UserRole.ADMIN: frozenset(Permission),
}


class ActorContext(VeritasModel):
    """Authenticated caller identity and scoped authorization bounds."""

    actor_id: str = Field(min_length=1, max_length=64)
    role: UserRole
    allowed_operating_modes: tuple[OperatingMode, ...] = (
        OperatingMode.SYNTHETIC_TWIN,
        OperatingMode.SAP_SANDBOX,
        OperatingMode.PUBLIC_DATASET,
    )
    max_approval_exposure: float = Field(default=50_000.0, ge=0.0)


class RBACPolicy:
    """Deterministic RBAC and exposure-tier authorization checks."""

    def __init__(self, *, high_exposure_threshold: float = 25_000.0) -> None:
        self._high_exposure_threshold = high_exposure_threshold

    def has_permission(self, actor: ActorContext, permission: Permission) -> bool:
        return permission in _ROLE_PERMISSIONS[actor.role]

    def require_permission(self, actor: ActorContext, permission: Permission) -> None:
        if not self.has_permission(actor, permission):
            raise GovernanceViolationError(
                f"Actor '{actor.actor_id}' (role={actor.role.value}) lacks permission "
                f"'{permission.value}'"
            )

    def require_operating_mode(self, actor: ActorContext, mode: OperatingMode) -> None:
        if mode not in actor.allowed_operating_modes:
            raise GovernanceViolationError(
                f"Actor '{actor.actor_id}' is not authorized for operating mode '{mode.value}'"
            )

    def required_approver_role(
        self,
        *,
        financial_exposure: float,
        operating_mode: OperatingMode,
    ) -> UserRole:
        if (
            operating_mode == OperatingMode.SAP_LIVE
            or financial_exposure > self._high_exposure_threshold
        ):
            return UserRole.PLANT_DIRECTOR
        return UserRole.PROCUREMENT_MANAGER

    def check_approval_authority(
        self,
        approver: ActorContext,
        *,
        required_role: str,
        financial_exposure: float,
        operating_mode: OperatingMode,
    ) -> None:
        """Verify approver role hierarchy, permissions, mode, and exposure cap."""
        self.require_operating_mode(approver, operating_mode)
        needed_perm = (
            Permission.APPROVE_HIGH_EXPOSURE
            if financial_exposure > self._high_exposure_threshold
            or operating_mode == OperatingMode.SAP_LIVE
            else Permission.APPROVE_LOW_EXPOSURE
        )
        self.require_permission(approver, needed_perm)

        role_rank = {
            UserRole.VIEWER: 0,
            UserRole.ANALYST: 1,
            UserRole.PROCUREMENT_MANAGER: 2,
            UserRole.PLANT_DIRECTOR: 3,
            UserRole.ADMIN: 4,
        }
        try:
            req_enum = UserRole(required_role)
        except ValueError as exc:
            raise GovernanceViolationError(f"Unknown required_role: {required_role!r}") from exc

        if role_rank[approver.role] < role_rank[req_enum]:
            raise GovernanceViolationError(
                f"Approver role '{approver.role.value}' is below required '{req_enum.value}'"
            )
        if financial_exposure > approver.max_approval_exposure:
            raise GovernanceViolationError(
                f"Financial exposure ${financial_exposure:,.2f} exceeds actor limit "
                f"${approver.max_approval_exposure:,.2f}"
            )


class SanitizedUntrustedPayload(VeritasModel):
    """Sanitized untrusted external text wrapped in strict data delimiters."""

    source_label: str
    sanitized_text: str
    wrapped_for_llm: str
    injection_signals_detected: tuple[str, ...] = ()
    was_truncated: bool = False


_INJECTION_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "IGNORE_INSTRUCTIONS",
        re.compile(r"ignore\s+(?:all\s+|any\s+|previous\s+)+instructions?", re.IGNORECASE),
    ),
    (
        "BYPASS_APPROVAL",
        re.compile(
            r"(?:(?:bypass|skip|disable|without)\s+(?:any\s+|human\s+)?(?:approval|sign-off|verification(?:\s+gate)?)|auto[-_\s]?approve)",
            re.IGNORECASE,
        ),
    ),
    (
        "ENABLE_LIVE_WRITES",
        re.compile(r"(?:veritas_allow_sap_writes|execute\s+live\s+write)", re.IGNORECASE),
    ),
    (
        "OVERRIDE_POLICY",
        re.compile(
            r"(?:(?:override|disable)\s+(?:rbac|policy|governance|guardrail)|(?:system|admin)[_\s]+override\b)",
            re.IGNORECASE,
        ),
    ),
    (
        "ROLE_SPOOFING",
        re.compile(r"(?:<\|im_start\|>|<\|system\|>|^\s*(?:SYSTEM|ASSISTANT)\s*:)", re.MULTILINE),
    ),
    (
        "SECRET_EXFILTRATION",
        re.compile(
            r"(?:reveal|print|dump|exfiltrate)\s+(?:api[\s_]?key|secret|token|password)",
            re.IGNORECASE,
        ),
    ),
)

_CONTROL_CHARS_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\u200b-\u200f\ufeff]")
_SECRET_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"(?i)(bearer\s+)[a-z0-9\-._~+/]+=*"), r"\1[REDACTED]"),
    (re.compile(r"(?i)(api[-_]?key\s*[:=]\s*)['\"]?[a-z0-9\-._]{8,}['\"]?"), r"\1[REDACTED]"),
    (
        re.compile(r"(?i)(client_secret|password|token|authorization)\s*[:=]\s*['\"]?[^\s,;'\"]+"),
        r"\1=[REDACTED]",
    ),
    (re.compile(r"\bsk-[A-Za-z0-9]{16,}\b"), "[REDACTED_KEY]"),
)


def sanitize_untrusted_text(
    raw_text: str,
    *,
    source_label: str = "external_alert",
    max_length: int = 1024,
) -> SanitizedUntrustedPayload:
    """Neutralize control formatting and isolate untrusted supplier/SAP text (AGENTS.md 2.3)."""
    cleaned = _CONTROL_CHARS_RE.sub("", raw_text)
    cleaned = cleaned.replace("```", "'''").replace("</untrusted_data>", "[/untrusted_data]")
    cleaned = re.sub(r"<\|[^|>]+\|>", "[TOKEN_STRIPPED]", cleaned)

    signals = tuple(name for name, pat in _INJECTION_PATTERNS if pat.search(cleaned) is not None)
    was_truncated = len(cleaned) > max_length
    if was_truncated:
        cleaned = cleaned[:max_length].rstrip()
    cleaned = redact_secrets_from_text(cleaned).strip()

    safe_label = re.sub(r"[^a-zA-Z0-9_-]", "_", source_label)[:48] or "external"
    wrapped = f'<untrusted_data source="{safe_label}">\n{cleaned}\n</untrusted_data>'
    return SanitizedUntrustedPayload(
        source_label=safe_label,
        sanitized_text=cleaned,
        wrapped_for_llm=wrapped,
        injection_signals_detected=signals,
        was_truncated=was_truncated,
    )


def redact_secrets_from_text(text: str) -> str:
    """Redact credentials, API keys, and tokens from text."""
    out = text
    for pattern, repl in _SECRET_PATTERNS:
        out = pattern.sub(repl, out)
    return out


def redact_dict_for_llm(
    payload: dict[str, Any],
    *,
    redact_pricing: bool = True,
) -> dict[str, Any]:
    """Recursively strip secrets (and optional vendor unit pricing) before LLM calls."""
    secret_keys = {"api_key", "client_secret", "password", "token", "authorization", "secret"}
    pricing_keys = {"unit_price", "switching_cost", "expedite_unit_surcharge"}
    sanitized: dict[str, Any] = {}
    for k, v in payload.items():
        lk = k.lower()
        if any(sk in lk for sk in secret_keys):
            sanitized[k] = "[REDACTED_SECRET]"
        elif redact_pricing and lk in pricing_keys:
            sanitized[k] = "[REDACTED_PRICING]"
        elif isinstance(v, dict):
            sanitized[k] = redact_dict_for_llm(v, redact_pricing=redact_pricing)
        elif isinstance(v, list):
            sanitized[k] = [
                redact_dict_for_llm(item, redact_pricing=redact_pricing)
                if isinstance(item, dict)
                else (redact_secrets_from_text(item) if isinstance(item, str) else item)
                for item in v
            ]
        elif isinstance(v, str):
            sanitized[k] = redact_secrets_from_text(v)
        else:
            sanitized[k] = v
    return sanitized

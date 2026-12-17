"""Shared domain value objects, enums, provenance, and uncertainty metadata."""

from datetime import UTC, datetime
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


def utc_now() -> datetime:
    """Return timezone-aware current UTC timestamp."""
    return datetime.now(tz=UTC)


class VeritasModel(BaseModel):
    """Base Pydantic model enforcing strict schemas and immutability."""

    model_config = ConfigDict(
        frozen=True,
        extra="forbid",
        str_strip_whitespace=True,
        validate_default=True,
    )


class OperatingMode(StrEnum):
    """Explicit system-wide operating mode surfaced in all responses and UI."""

    SYNTHETIC_TWIN = "SYNTHETIC_TWIN"
    SAP_SANDBOX = "SAP_SANDBOX"
    PUBLIC_DATASET = "PUBLIC_DATASET"
    SAP_LIVE = "SAP_LIVE"


class SourceSystemType(StrEnum):
    """Origin provenance tag required on every enterprise record."""

    SAP_LIVE = "sap_live"
    SAP_SANDBOX = "sap_sandbox"
    SYNTHETIC_TWIN = "synthetic_twin"
    PUBLIC_DATASET = "public_dataset"


class CertificateType(StrEnum):
    """Epistemic classification for robustness calculations (AGENTS.md 1.3)."""

    EXACT = "EXACT"
    CERTIFIED_LOWER_BOUND = "CERTIFIED_LOWER_BOUND"
    FEASIBLE_UPPER_BOUND = "FEASIBLE_UPPER_BOUND"
    HEURISTIC_ESTIMATE = "HEURISTIC_ESTIMATE"


class ApprovalStatus(StrEnum):
    """Lifecycle states of a human approval request."""

    PENDING_APPROVAL = "PENDING_APPROVAL"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"
    EXPIRED = "EXPIRED"


class ExecutionMode(StrEnum):
    """Execution target mode for authorized business actions."""

    SIMULATED = "SIMULATED"
    DRY_RUN = "DRY_RUN"
    LIVE_AUTHORIZED = "LIVE_AUTHORIZED"


class SourceProvenance(VeritasModel):
    """Traceability record identifying exact origin of an enterprise entity."""

    source_type: SourceSystemType
    system_id: str = Field(min_length=1, max_length=128)
    endpoint: str = Field(min_length=1, max_length=256)
    retrieved_at: datetime = Field(default_factory=utc_now)
    raw_record_hash: str | None = Field(default=None, max_length=128)
    is_simulated: bool
    notes: str | None = Field(default=None, max_length=512)

    @model_validator(mode="after")
    def validate_simulation_flag(self) -> "SourceProvenance":
        """Ensure synthetic records never claim non-simulated provenance."""
        if self.source_type == SourceSystemType.SYNTHETIC_TWIN and not self.is_simulated:
            raise ValueError("SYNTHETIC_TWIN provenance must set is_simulated=True")
        return self


class UncertaintyMetadata(VeritasModel):
    """Explicit uncertainty and missingness metadata for observed parameters."""

    std_error: float | None = Field(default=None, ge=0.0)
    lower_95: float | None = None
    upper_95: float | None = None
    completeness_score: float = Field(default=1.0, ge=0.0, le=1.0)
    distribution_family: str | None = Field(default=None, max_length=64)
    is_imputed: bool = False

    @model_validator(mode="after")
    def validate_interval_order(self) -> "UncertaintyMetadata":
        """Ensure interval bounds satisfy lower_95 <= upper_95 when both present."""
        if (
            self.lower_95 is not None
            and self.upper_95 is not None
            and self.lower_95 > self.upper_95
        ):
            raise ValueError("lower_95 must be <= upper_95")
        return self


class QuantityWithUnit(VeritasModel):
    """Non-negative physical quantity paired with explicit measurement unit."""

    value: float = Field(ge=0.0)
    unit: str = Field(min_length=1, max_length=16)

    @field_validator("unit")
    @classmethod
    def normalize_unit(cls, value: str) -> str:
        """Normalize physical unit string to uppercase."""
        normalized = value.strip().upper()
        if not normalized:
            raise ValueError("unit must be non-empty")
        return normalized


class MoneyAmount(VeritasModel):
    """Monetary value with explicit ISO-4217 currency code."""

    amount: float
    currency: str = Field(default="USD", min_length=3, max_length=3)

    @field_validator("currency")
    @classmethod
    def normalize_currency(cls, value: str) -> str:
        """Require 3-letter uppercase currency code."""
        code = value.strip().upper()
        if len(code) != 3 or not code.isalpha():
            raise ValueError("currency must be a 3-letter alphabetic ISO code")
        return code

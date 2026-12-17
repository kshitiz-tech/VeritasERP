"""Typed exception hierarchy for VeritasERP."""


class VeritasError(Exception):
    """Base exception for all VeritasERP domain and infrastructure errors."""


class DomainValidationError(VeritasError):
    """Raised when an enterprise domain invariant is violated."""


class ProviderError(VeritasError):
    """Base error for ERP data providers."""


class ReadOnlyProviderError(ProviderError):
    """Raised when a mutating write is attempted on a read-only provider."""


class ProviderAuthError(ProviderError):
    """Raised when authentication credentials are missing or rejected."""


class ProviderRateLimitError(ProviderError):
    """Raised when upstream API rate limits remain exhausted after retries."""


class ProviderSchemaError(ProviderError):
    """Raised when an external ERP payload fails schema validation."""


class GovernanceViolationError(VeritasError):
    """Raised when an operation violates RBAC, approval, or safety policies."""

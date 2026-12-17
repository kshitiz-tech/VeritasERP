# Contributing to VeritasERP

Thank you for contributing to VeritasERP. Please read [AGENTS.md](AGENTS.md) before opening a pull request.

## Engineering & Scientific Standards
- Python 3.12+ with strict typing (`uv run mypy backend` must pass cleanly).
- Formatting and linting via `ruff` (`uv run ruff check .` and `uv run ruff format --check .`).
- Every new domain invariant, SAP contract parser, optimization model, or robustness calculation must include unit tests covering nominal behavior, boundary cases, and failure modes.
- Core packages are Apache-2.0 licensed. Do not import `pm4py` (AGPL-3.0) into core backend runtime modules (see [ADR-0003](docs/decisions/ADR-0003-pm4py-agpl-isolation.md)).
- Never commit `.env` files, SAP API keys, OAuth credentials, or unredacted customer/vendor records.

.PHONY: sync lint format-check typecheck test test-cov db-up db-down migrate sap-smoke

sync:
	uv sync --extra dev

lint:
	uv run ruff check .

format-check:
	uv run ruff format --check .

typecheck:
	uv run mypy backend

test:
	uv run pytest tests/unit tests/integration

test-cov:
	uv run pytest tests/unit tests/integration --cov=backend/domain --cov=backend/integrations --cov=backend/persistence --cov-report=term-missing

db-up:
	docker compose up -d postgres

db-down:
	docker compose down

migrate:
	uv run alembic -c backend/persistence/alembic.ini upgrade head

sap-smoke:
	uv run python -m scripts.verify_sap_sandbox

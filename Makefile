.PHONY: sync lint format-check typecheck test test-cov db-up db-down migrate sap-smoke demo-prototype process-mining benchmarks dev api-dev frontend-dev frontend-build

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

demo-prototype:
	uv run python -m scripts.run_prototype --seed 42

process-mining:
	uv run python -m experiments.process_mining.bpi2019_pipeline

benchmarks:
	uv run python -m experiments.benchmarks.run_suite

dev:
	@echo "Starting VeritasERP API (http://127.0.0.1:8000) and UI (http://127.0.0.1:5173)..."
	@bash -c 'trap "kill 0" EXIT INT TERM; .venv/bin/uvicorn backend.api.app:app --host 127.0.0.1 --port 8000 & (cd frontend && npm run dev -- --host 127.0.0.1 --port 5173) & wait'

api-dev:
	.venv/bin/uvicorn backend.api.app:app --reload --host 127.0.0.1 --port 8000

frontend-dev:
	cd frontend && npm run dev -- --host 127.0.0.1 --port 5173

frontend-build:
	cd frontend && npm run typecheck && npm run build

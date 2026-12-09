.PHONY: install migrate seed api web test lint benchmark

PYTHON := .venv/Scripts/python.exe

install:
	$(PYTHON) -m pip install -e ".[dev]"

migrate:
	$(PYTHON) -m alembic upgrade head

seed:
	$(PYTHON) scripts/seed_demo.py

api:
	$(PYTHON) -m uvicorn apps.api.main:app --reload --host 0.0.0.0 --port 8000

web:
	cd apps/web && npm run dev

test:
	$(PYTHON) -m pytest -v

lint:
	$(PYTHON) -m ruff check .
	cd apps/web && npm run lint && npx tsc --noEmit

benchmark:
	$(PYTHON) scripts/run_ml_benchmark.py
	$(PYTHON) scripts/run_anomaly_benchmark.py
	$(PYTHON) scripts/run_simulation_benchmark.py
	$(PYTHON) scripts/run_perf_benchmark.py

.PHONY: help up down build test api web seed eval migrate fmt

help: ## Show this help
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "\033[36m%-12s\033[0m %s\n", $$1, $$2}'

up: ## Start Postgres, Qdrant, Redis, API and worker
	docker compose up -d --build

down: ## Stop all services
	docker compose down

build: ## Rebuild API + web images
	docker compose build

migrate: ## Apply Alembic migrations
	cd apps/api && alembic upgrade head

test: ## Run backend unit tests (pytest)
	cd apps/api && ../.venv/bin/python -m pytest -q

api: ## Run API locally with auto-reload (needs infra running)
	cd apps/api && ../.venv/bin/python -m uvicorn app.main:app --reload --host 0.0.0.0 --port 8000

web: ## Run Next.js dev server
	cd apps/web && npm run dev

seed: ## Ingest seed textbooks (Phase 2)
	cd apps/api && ../.venv/bin/python -m app.scripts.seed_textbooks

eval: ## Run RAGAS + SymPy evaluation harness (Phase 6)
	python evals/run_ragas_eval.py
	python evals/run_sympy_stress.py

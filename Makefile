.PHONY: help dev build test migrate lint clean logs shell-api shell-worker restart restart-backend pull-models

# ─── Variables ───────────────────────────────────────────────────────────────
COMPOSE      = docker compose
API_SERVICE  = api
WORKER_SVC   = celery-worker
DB_PATH      = ./data/jumpchain.db
INIT_SQL     = ./data/init.sql

help:  ## Show this help
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-18s\033[0m %s\n", $$1, $$2}'

# ─── Environment ─────────────────────────────────────────────────────────────
.env:
	@cp .env.example .env
	@echo "✅  .env created from .env.example — fill in your API keys."

env: .env  ## Bootstrap .env from .env.example

# ─── Database ────────────────────────────────────────────────────────────────
migrate:  ## Run SQLite schema migration (idempotent)
	@mkdir -p ./data
	@sqlite3 $(DB_PATH) < $(INIT_SQL)
	@echo "✅  Database migrated → $(DB_PATH)"

# ─── Docker ──────────────────────────────────────────────────────────────────
dev: env migrate  ## Start all services in development mode
	$(COMPOSE) up --build -V

dev-bg: env migrate  ## Start all services in background
	$(COMPOSE) up --build -V -d

build:  ## Build production images
	ENVIRONMENT=production $(COMPOSE) build

up:  ## Start already-built services
	$(COMPOSE) up -d

down:  ## Stop all services
	$(COMPOSE) down

restart:  ## Restart a service — usage: make restart s=api
	$(COMPOSE) restart $(s)

restart-backend:  ## Restart API + Celery worker (do this after changing backend code or .env: the worker does not hot-reload)
	$(COMPOSE) restart $(API_SERVICE) $(WORKER_SVC)

pull-models:  ## Pull the Ollama models the app uses (needs the ollama CLI on the host)
	ollama pull $${OLLAMA_MODEL:-llama3}
	ollama pull $${OLLAMA_EMBED_MODEL:-nomic-embed-text}
	ollama pull $${OLLAMA_VISION_MODEL:-llama3.2-vision}

logs:  ## Tail logs for all services
	$(COMPOSE) logs -f

logs-api:  ## Tail API logs
	$(COMPOSE) logs -f $(API_SERVICE)

logs-worker:  ## Tail Celery worker logs
	$(COMPOSE) logs -f $(WORKER_SVC)

# ─── Shells ──────────────────────────────────────────────────────────────────
shell-api:  ## Open a shell in the API container
	$(COMPOSE) exec $(API_SERVICE) bash

shell-worker:  ## Open a shell in the Celery worker container
	$(COMPOSE) exec $(WORKER_SVC) bash

# ─── Testing ─────────────────────────────────────────────────────────────────
test:  ## Run backend tests
	$(COMPOSE) exec $(API_SERVICE) pytest -v

test-local:  ## Run backend tests locally (requires venv)
	cd backend && python -m pytest -v

# ─── Linting ─────────────────────────────────────────────────────────────────
lint:  ## Lint frontend and backend
	cd frontend && npm run lint
	cd backend && python -m ruff check app

# ─── Clean ───────────────────────────────────────────────────────────────────
clean:  ## Remove containers, volumes, and local data
	$(COMPOSE) down -v
	rm -rf ./data/jumpchain.db ./data/chroma ./storage/uploads/* ./storage/docs/* ./storage/images/*
	@echo "⚠️  Cleaned. Run 'make dev' to start fresh."

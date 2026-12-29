# Uses uv from PATH, or a private copy in .tools/ so nothing is installed globally.
UV := $(shell command -v uv 2>/dev/null || echo $(CURDIR)/.tools/bin/uv)
PYTHON ?= python3
PORT ?= 8000
RUN := cd backend && $(UV) run
NPM := npm --prefix frontend
CLI := $(RUN) patchmark

.DEFAULT_GOAL := help
.PHONY: help install setup infra infra-stop migrate sandbox-build seed dashboard start worker api api-types doctor verify-tasks demo test test-fast test-docker lint format \
	dashboard-dev dashboard-check

help: ## Show this help
	@grep -E '^[a-z-]+:.*## ' $(MAKEFILE_LIST) | awk -F ':.*## ' '{printf "  %-15s %s\n", $$1, $$2}'

.tools/bin/uv:
	$(PYTHON) -m venv .tools
	.tools/bin/pip install --quiet --disable-pip-version-check uv

install: setup sandbox-build infra migrate seed dashboard ## Prepare everything once, then use `make start`
	@echo "Ready. Run 'make start' and open http://127.0.0.1:$(PORT)"

setup: $(if $(filter $(CURDIR)/%,$(UV)),.tools/bin/uv) ## Install the Python dependencies
	cd backend && $(UV) sync

infra: ## Start PostgreSQL and Redis
	docker compose up --detach --wait

infra-stop: ## Stop PostgreSQL and Redis; data is kept
	docker compose stop

migrate: ## Update the database schema
	$(RUN) alembic upgrade head

sandbox-build: ## Build the image that runs generated code
	docker build --tag patchmark-sandbox-python:3.13 sandbox

seed: ## Add built-in tasks and mock models
	$(CLI) seed

dashboard: ## Build the dashboard (needs Node.js 22.22 or later)
	@command -v npm >/dev/null || { echo "Install Node.js 22.22 or later first: https://nodejs.org"; exit 1; }
	$(NPM) ci --no-fund --no-audit
	$(NPM) run build

start: infra ## Run everything at http://127.0.0.1:8000; Ctrl-C stops it
	@$(MAKE) --no-print-directory -j2 worker api

worker: ## Run only the worker that executes benchmarks
	cd backend && PATCHMARK_LOG_FORMAT=console $(UV) run celery --app patchmark.workers.celery_app worker \
		--beat --schedule .celerybeat-schedule --concurrency 2 --loglevel info

api: ## Run the API and the dashboard at http://127.0.0.1:8000
	cd backend && PATCHMARK_LOG_FORMAT=console $(UV) run uvicorn --factory patchmark.api.app:build \
		--host 127.0.0.1 --port $(PORT) --no-access-log

doctor: ## Check the local environment
	@$(CLI) doctor

verify-tasks: ## Prove that every built-in task's tests work
	$(CLI) tasks verify

demo: ## Run a small simulated benchmark (needs `make worker` in another terminal)
	$(CLI) run --task duplicate-event-processing --model mock-success --model mock-mixed \
		--runs 4 --wait

test: ## Run all tests (needs infra and the sandbox image)
	$(RUN) pytest --numprocesses auto --dist loadfile

test-fast: ## Run the tests that start no containers
	$(RUN) pytest --numprocesses auto --dist loadfile -m "not docker"

test-docker: ## Run only the tests that start containers
	$(RUN) pytest --numprocesses auto --dist loadfile -m docker

lint: ## Check formatting, lint rules and types
	$(RUN) ruff format --check . && $(UV) run ruff check . && $(UV) run mypy

dashboard-dev: ## Run the dashboard at http://127.0.0.1:5173 with live reload (needs `make start`)
	$(NPM) run dev

dashboard-check: ## Check the dashboard: format, lint rules, types and tests
	$(NPM) run lint && $(NPM) run types && $(NPM) test

api-types: ## Update the dashboard's types after changing the API
	$(RUN) python -c "import json; from patchmark.api.app import build; print(json.dumps(build().openapi()))" \
		> ../frontend/openapi.json
	$(NPM) run api

format: ## Format the code and fix lint findings
	$(RUN) ruff format . && $(UV) run ruff check --fix .

# Uses uv from PATH, or a private copy in .tools/ so nothing is installed globally.
UV := $(shell command -v uv 2>/dev/null || echo $(CURDIR)/.tools/bin/uv)
PYTHON ?= python3
PORT ?= 8000
RUN := cd backend && $(UV) run
CLI := $(RUN) patchmark

.DEFAULT_GOAL := help
.PHONY: help setup infra infra-stop migrate sandbox-build seed worker api doctor verify-tasks demo test test-fast test-docker lint format

help: ## Show this help
	@grep -E '^[a-z-]+:.*## ' $(MAKEFILE_LIST) | awk -F ':.*## ' '{printf "  %-15s %s\n", $$1, $$2}'

.tools/bin/uv:
	$(PYTHON) -m venv .tools
	.tools/bin/pip install --quiet --disable-pip-version-check uv

setup: $(if $(filter $(CURDIR)/%,$(UV)),.tools/bin/uv) ## Install dependencies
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

worker: ## Run the worker that executes benchmarks (keep it running)
	cd backend && PATCHMARK_LOG_FORMAT=console $(UV) run celery --app patchmark.workers.celery_app worker \
		--beat --schedule .celerybeat-schedule --concurrency 2 --loglevel info

api: ## Run the REST API; its documentation is at http://127.0.0.1:8000/docs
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

format: ## Format the code and fix lint findings
	$(RUN) ruff format . && $(UV) run ruff check --fix .

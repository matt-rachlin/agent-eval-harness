# agent-eval-harness — developer targets
.DEFAULT_GOAL := help

UV       ?= uv
PNPM     ?= pnpm
PYTHON   ?= $(UV) run python
PORT     ?= 8000
WEB_PORT ?= 5173
COMPOSE  ?= docker compose

.PHONY: help
help: ## Show this help.
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) \
		| sort \
		| awk 'BEGIN {FS = ":.*?## "}; {printf "  %-12s %s\n", $$1, $$2}'

.PHONY: install
install: ## Install Python + web dependencies.
	$(UV) sync --all-extras --dev
	cd web && $(PNPM) install --frozen-lockfile

.PHONY: dev
dev: ## Run API server and web dev server concurrently.
	@echo "starting aeh serve on :$(PORT) and vite on :$(WEB_PORT)"
	@$(UV) run aeh serve --port $(PORT) --reload & \
	  api_pid=$$!; \
	  (cd web && $(PNPM) dev --port $(WEB_PORT)) & \
	  web_pid=$$!; \
	  trap "kill $$api_pid $$web_pid 2>/dev/null" EXIT; \
	  wait

.PHONY: test
test: ## Run the full test suite with coverage.
	$(UV) run pytest tests/ \
	  --cov=src/agent_eval_harness \
	  --cov-report=term-missing \
	  --cov-report=xml

.PHONY: test-fast
test-fast: ## Run unit + property tests (skip integration).
	$(UV) run pytest tests/unit tests/property -m "not integration" -q

.PHONY: test-integration
test-integration: ## Run integration tests only.
	$(UV) run pytest tests/integration -m integration -v

.PHONY: lint
lint: ## Ruff check + format check + mypy.
	$(UV) run ruff check .
	$(UV) run ruff format --check .
	$(UV) run mypy src

.PHONY: fmt
fmt: ## Auto-format with ruff.
	$(UV) run ruff format .
	$(UV) run ruff check --fix .

.PHONY: build
build: ## Build web assets and Python wheel.
	cd web && $(PNPM) build
	$(UV) build

.PHONY: docker
docker: ## Build the local Docker image.
	$(COMPOSE) build aeh

.PHONY: docker-up
docker-up: ## Bring up the full stack.
	$(COMPOSE) up -d --build

.PHONY: docker-demo
docker-demo: ## Bring up stack with the demo overlay.
	$(COMPOSE) -f docker-compose.yml -f docker-compose.demo.yml up -d --build

.PHONY: docker-down
docker-down: ## Tear down the stack.
	$(COMPOSE) down

.PHONY: clean
clean: ## Remove caches, build outputs, and the local data dir.
	rm -rf .pytest_cache .ruff_cache .mypy_cache .hypothesis htmlcov
	rm -rf dist build *.egg-info src/*.egg-info
	rm -rf web/dist web/.vite web/tsconfig.*.tsbuildinfo
	rm -f coverage.xml .coverage junit.xml
	find . -type d -name __pycache__ -prune -exec rm -rf {} +

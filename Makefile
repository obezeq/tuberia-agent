.DEFAULT_GOAL := help

.PHONY: help setup format lint types test check audit hooks

help: ## Show this list
	@grep -hE '^[a-z-]+:.*## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*## "} {printf "  %-8s %s\n", $$1, $$2}'

setup: ## Install the locked dependencies and the git hooks
	uv sync --locked
	uv run --no-sync pre-commit install

format: ## Format the code and apply safe lint fixes
	uv run --no-sync ruff check --fix
	uv run --no-sync ruff format

lint: ## Check lint rules and formatting without changing files
	uv run --no-sync ruff check
	uv run --no-sync ruff format --check

types: ## Type-check the package
	uv run --no-sync mypy

test: ## Run the offline tests with coverage
	uv run --no-sync pytest -m "not network" --cov=tuberia_agent --cov-report=term-missing

check: lint types test ## Run everything CI runs on the code

audit: ## Look up known vulnerabilities in the locked dependencies (needs network)
	uv audit --locked --preview-features audit-command

hooks: ## Run every git hook on every file
	uv run --no-sync pre-commit run --all-files

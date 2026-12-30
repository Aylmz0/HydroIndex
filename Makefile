.PHONY: setup lint test test-miner verify verify-licenses verify-docs verify-backup a11y perf verify-gold verify-db audit-metadata clean web-ui-install web-ui-typecheck web-ui-build

setup:
	uv sync

lint:
	uv run ruff check packages
	uv run ruff format --check packages

test:
	uv run pytest packages -q

test-miner:
	uv run pytest packages/miner/tests -q

verify:
	uv run python -m hydroindex_verify.cli all --root . --output verification

verify-licenses:
	uv run python -m hydroindex_verify.cli licenses --root . --output verification

verify-docs:
	uv run python -m hydroindex_verify.cli docs --root .

verify-backup:
	uv run python -m hydroindex_verify.cli backup --source data/HydroIndex.sqlite --output verification/backup

a11y:
	uv run python -m hydroindex_verify.cli a11y --root . --output verification

perf:
	uv run python -m hydroindex_verify.cli perf --root . --output verification

verify-gold:
	uv run python -m hydroindex_verify.cli gold --root .

verify-db:
	uv run python -m hydroindex_verify.cli db --root .

audit-metadata:
	uv run python -m hydroindex_extract.audit_metadata_links --db data/HydroIndex.sqlite --output-dir verification/metadata-audit

clean:
	find packages -name __pycache__ -type d -exec rm -rf {} + 2>/dev/null; true
	rm -rf .coverage coverage.xml

.PHONY: bundle
bundle: ## Build compact flagship bundle (issue #28) into bundle-output/
	uv run python -m hydroindex_extract.bundle_cli --db data/HydroIndex.sqlite --gold-dir data/gold/habitat --output-dir bundle-output

web-ui-install: ## Install frontend deps (local/CI only; no Node on VDS)
	cd packages/web-ui && npm install

web-ui-typecheck: ## svelte-check (local/CI only)
	cd packages/web-ui && npm run check

web-ui-build: ## Static SvelteKit build into packages/web-ui/dist (local/CI only)
	cd packages/web-ui && npm run build

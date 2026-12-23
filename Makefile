.PHONY: setup run check format
setup:
	uv sync --locked
run:
	uv run python -m inference_gateway
check:
	uv run ruff check src tests scripts live-runner/tooling live-runner/tests live-runner/mock
	uv run ruff format --check src tests scripts live-runner/tooling live-runner/tests live-runner/mock
	uv run mypy
	uv run pytest -q
	uv run python scripts/check_docs.py
format:
	uv run ruff check --fix src tests scripts live-runner/tooling live-runner/tests live-runner/mock
	uv run ruff format src tests scripts live-runner/tooling live-runner/tests live-runner/mock

.PHONY: check-portal
check-portal:
	cd portal/server && uv run ruff check src tests
	cd portal/server && uv run ruff format --check src tests
	cd portal/server && uv run mypy
	cd portal/server && uv run pytest -q

.PHONY: test-live
test-live:
	uv run python scripts/test-live-provider.py

.PHONY: test-live-sdks
test-live-sdks:
	uv run python scripts/test-live-sdks.py $(ARGS)

.PHONY: test-accounting-live
test-accounting-live:
	uv run python scripts/test-accounting-http.py

.PHONY: test-mock
test-mock:
	uv run python scripts/test-mock-network.py

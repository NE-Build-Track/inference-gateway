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

.PHONY: check-portal run-portal
# Tries the pages by hand: a gateway, both portals and a stand-in for Resend, all on this computer.
run-portal:
	cd portal/web && pnpm install --frozen-lockfile && pnpm generate && pnpm build
	cd portal/server && uv run python scripts/local.py
check-portal: check-portal-server check-portal-web

.PHONY: check-portal-server check-portal-web check-portal-journeys
check-portal-server:
	cd portal/server && uv run ruff check src tests scripts
	cd portal/server && uv run ruff format --check src tests scripts
	cd portal/server && uv run mypy
	cd portal/server && uv run pytest -q
	cd portal/server && uv run python scripts/describe.py --check
check-portal-web:
	cd portal/web && pnpm install --frozen-lockfile
	cd portal/web && pnpm generate && pnpm lint && pnpm types && pnpm test:rules && pnpm test
	cd portal/web && pnpm build
# Chrome, Firefox and Safari's engine. Their system libraries: pnpm exec playwright install --with-deps
check-portal-journeys:
	cd portal/web && pnpm install --frozen-lockfile && pnpm generate && pnpm build && pnpm journeys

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

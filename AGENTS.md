# Repository map

Read [README.md](README.md) for setup and [ARCHITECTURE.md](ARCHITECTURE.md) for boundaries.
The repository is the source of truth; record durable decisions here.

## Find the right context

- [Documentation index](docs/index.md): navigation and ownership.
- [Compatibility contract](docs/product-specs/compatibility.md): supported behavior and limits.
- [Livepeer integration](docs/design-docs/livepeer.md): model routing and engine lifecycle.
- [Backend guide](docs/design-docs/backends.md): ports, event order, resource ownership.
- [Design decisions](docs/design-docs/decisions.md): rationale and revisit triggers.
- [Quality status](docs/QUALITY.md): verified properties and gaps.
- [Operations](docs/OPERATIONS.md): run, diagnose, and configure.
- [Execution plans](docs/exec-plans/index.md): active work and completed decisions.
- [Technical debt](docs/exec-plans/tech-debt-tracker.md): known limitations.
- [References](docs/references/index.md): API sources and design guidance.

## Working rules

1. Define acceptance behavior before changing a protocol or backend contract.
2. Keep `core` independent of frameworks, protocol DTOs, configuration, and I/O clients.
3. Translate provider formats in `adapters`; select implementations only in `app.py` and `runtime.py`.
4. Pass collaborators explicitly. Do not add service locators or import-time clients.
5. Preserve cancellation, deadlines, and async-generator cleanup on every backend path.
6. Reject unsupported inputs explicitly. Expand the compatibility document with each feature.
7. Test meaningful behavior with fakes, SDK contracts, and failure cases.
8. Run `make check` before handoff; build the package when packaging changes.
9. Write documentation for the developer's task using the Sense of Style guidance.
10. Capture complex work in `docs/exec-plans/active`; move it to `completed` when verified.
11. Put unresolved limitations in the debt tracker; do not describe planned features as shipped.
12. Do not log prompts, tool arguments/results, secrets, or raw backend exceptions.
13. Never add co-author attribution or trailers to commit messages or PR descriptions.

## Web pages

The portal's pages are in `portal/web`; read [its guide](portal/README.md) first. Three skills in `.claude/skills` guide them:

- `modern-css`: all styling. Use the platform; add no CSS or component library.
- `semantic-html`: which elements a view uses. Its ban on CSS, classes and scripts is for static pages, so it doesn't apply.
- `google-seo`: only pages that anyone can open. Everything behind sign-in stays `noindex`.

## Commands

- `uv sync --locked`: install the reproducible environment.
- `make run`: start on loopback port 8000.
- `uv run python -m inference_gateway --port 8001`: isolate a worktree's server.
- `make check`: run the same checks as CI.
- `make check-portal`: check the portal, which has its own packages.
- `make check-portal-journeys`: walk through the portal's pages in three browsers.
- `make run-portal`: try the portal's pages on this computer. No email is sent.
- `make format`: apply lint fixes and formatting.
- `uv build`: build wheel and source distribution.

- [Users and accounting](docs/design-docs/accounting.md): keys, retail/wholesale and reporting.

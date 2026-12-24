# syntax=docker/dockerfile:1
# One image for both portals; PORTAL_KIND says which one a container is. Build it from this folder.
# The brand is part of the pages, so put yours in brand/ first.
FROM node:26-trixie-slim AS web
WORKDIR /portal/web
COPY web/package.json web/pnpm-lock.yaml web/pnpm-workspace.yaml ./
# Node no longer brings pnpm. package.json names the version, and the lockfile everything else.
RUN npm install --global "$(node -p 'require("./package.json").packageManager')" \
    && pnpm install --frozen-lockfile
COPY brand ../brand
COPY web ./
RUN pnpm generate && pnpm build

FROM python:3.12-slim-trixie AS python
COPY --from=ghcr.io/astral-sh/uv:0.14.0 /uv /bin/
WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy
COPY server/pyproject.toml server/uv.lock server/.python-version ./
RUN --mount=type=cache,target=/root/.cache/uv uv sync --frozen --no-dev --no-install-project
COPY server/src ./src
RUN --mount=type=cache,target=/root/.cache/uv uv sync --frozen --no-dev --no-editable

FROM python:3.12-slim-trixie
RUN groupadd --gid 10001 portal && useradd --uid 10001 --gid portal --no-create-home portal \
    && mkdir -p /data && chown 10001:10001 /data
COPY --from=python /app/.venv /app/.venv
COPY --from=web /portal/web/dist /app/site
COPY brand/brand.json /app/brand.json
# COPY keeps the checkout's modes, and the portal's own user must read these.
RUN chmod -R a+rX /app/site /app/brand.json
ENV PATH=/app/.venv/bin:$PATH \
    PORTAL_SITE_DIR=/app/site \
    PORTAL_BRAND_FILE=/app/brand.json
VOLUME ["/data"]
USER 10001:10001
EXPOSE 8080
CMD ["python", "-m", "inference_portal", "--host", "0.0.0.0", "--port", "8080"]

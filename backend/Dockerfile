FROM python:3.14
COPY --from=ghcr.io/astral-sh/uv:0.9.26 /uv /uvx /bin/
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy PATH="/app/.venv/bin:$PATH"
WORKDIR /app
COPY pyproject.toml uv.lock compose.yml ./
COPY backend/pyproject.toml backend/pyproject.toml
RUN uv sync --frozen --package app --group dev --no-install-workspace
COPY backend/app backend/app
COPY backend/alembic.ini backend/alembic.ini
COPY backend/tests backend/tests
COPY samples/cases /app/samples/cases
COPY eval/manifest.json /app/eval/manifest.json
COPY samples/development/manifest.json /app/samples/development/manifest.json
COPY contracts /app/contracts
RUN uv sync --frozen --package app --group dev
WORKDIR /app/backend
CMD ["fastapi", "run", "--workers", "1"]

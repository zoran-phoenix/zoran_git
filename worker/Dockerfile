FROM python:3.11-slim@sha256:7032841967d07aa3353905945dc186901c89b6b319c61425f4439f677a4a8a34
COPY --from=ghcr.io/astral-sh/uv:0.9.26 /uv /bin/uv
RUN sed -i s/http:/https:/g /etc/apt/sources.list.d/debian.sources && apt-get update && apt-get install -y --no-install-recommends libgomp1 libglib2.0-0 libgl1 fonts-wqy-zenhei && rm -rf /var/lib/apt/lists/*
ENV HOME=/models UV_LINK_MODE=copy UV_CACHE_DIR=/tmp/uv-cache PATH="/app/worker/.venv/bin:$PATH" OMP_NUM_THREADS=2 OPENBLAS_NUM_THREADS=2
WORKDIR /app/worker
COPY worker/pyproject.toml worker/uv.lock ./
RUN uv sync --frozen
COPY worker/app app
COPY worker/tests tests
COPY worker/model-hashes.json ./
COPY contracts /app/contracts
COPY samples/development/ocr-smoke /app/samples/development/ocr-smoke
RUN mkdir -p /models && chown 10001:10001 /models
USER 10001:10001
CMD ["python", "-m", "app.main"]

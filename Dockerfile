FROM node:22-alpine AS frontend
WORKDIR /build
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

FROM python:3.12-slim

WORKDIR /app

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PATH="/app/.venv/bin:$PATH"

# libheif1 backs pillow-heif; sqlite3 is here for the backup pre-hook's
# `.backup` command and for poking at the database in an incident.
RUN apt-get update && apt-get install -y --no-install-recommends \
      libheif1 sqlite3 curl \
    && rm -rf /var/lib/apt/lists/*

RUN pip install --no-cache-dir uv

# Dependencies resolve in their own layer, so editing application code does not
# reinstall them. --no-install-project because the source is not copied yet.
COPY backend/pyproject.toml backend/uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project

COPY backend/ ./
RUN uv sync --frozen --no-dev

# Served by FastAPI at "/" once present; app/main.py falls back to a placeholder
# page when this directory is missing.
COPY --from=frontend /build/dist ./static

RUN useradd -u 10001 -m app \
    && mkdir -p /data \
    && chown -R app /data /app
USER app

VOLUME ["/data"]
EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD curl -fsS http://localhost:8000/healthz || exit 1

CMD ["sh", "-c", "alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port 8000"]

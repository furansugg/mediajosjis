# Stage 1: Build Frontend Static Assets with Bun
FROM oven/bun:1-slim AS frontend-builder
WORKDIR /build/frontend
COPY frontend/package.json frontend/bun.lock* ./
RUN bun install --frozen-lockfile || bun install
COPY frontend/ ./
RUN bun run build

# Stage 2: Python 3.12 Backend + FFmpeg + libass + Cross-Platform Fonts
FROM python:3.12-slim AS runtime
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_SYSTEM_PYTHON=1 \
    DATA_DIR=/app/data \
    BACKEND_HOST=0.0.0.0 \
    BACKEND_PORT=8000 \
    SUBTITLE_FONT="DejaVu Sans"

RUN apt-get update && apt-get install -y --no-install-recommends \
    ffmpeg \
    fonts-dejavu-core \
    fonts-liberation \
    ca-certificates \
    curl \
    && rm -rf /var/lib/apt/lists/*

RUN pip install --no-cache-dir uv

WORKDIR /app/backend
COPY backend/pyproject.toml ./
RUN uv sync --no-dev

COPY backend/ ./
COPY --from=frontend-builder /build/frontend/dist /app/frontend/dist

RUN mkdir -p /app/data/media /app/data/assets

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
  CMD curl -fsS http://127.0.0.1:8000/api/health/ping || exit 1

ENTRYPOINT ["uv", "run", "--no-sync", "mediajosjis"]
CMD ["server", "--host", "0.0.0.0", "--port", "8000"]

# Multi-stage Dockerfile for PVS-Open Cloud Mode (Render / Google Cloud Run / Fly.io / Railway)

FROM node:20-alpine AS frontend-builder
WORKDIR /app/frontend
COPY frontend/package*.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

FROM python:3.11-slim AS runtime
WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PVS_OPEN_CLOUD_MODE=true \
    PVS_OPEN_HOST=0.0.0.0 \
    PVS_OPEN_DATA_DIR=/data

COPY pyproject.toml README.md ./
COPY backend/ ./backend/
COPY --from=frontend-builder /app/backend/pvs_open/static ./backend/pvs_open/static

RUN pip install --no-cache-dir . && mkdir -p /data

EXPOSE 8788
CMD ["sh", "-c", "exec pvs-open serve --host 0.0.0.0 --port ${PORT:-8788}"]

FROM node:22-slim AS web-build
WORKDIR /build
COPY web/package.json web/package-lock.json ./
RUN npm ci
COPY web/ ./
RUN npm run build

FROM python:3.12-slim
COPY --from=ghcr.io/astral-sh/uv:0.12.18 /uv /usr/local/bin/uv
ENV UV_PROJECT_ENVIRONMENT=/app/.venv \
    PATH="/app/.venv/bin:$PATH" \
    HOME=/home/user \
    PUBLIC_DEMO_MODE=true \
    DATABASE_PATH=/app/data/rag_workbench.db \
    PORT=7860 \
    PYTHONUNBUFFERED=1 \
    UV_PYTHON_DOWNLOADS=never
RUN useradd -m -u 1000 user \
    && mkdir -p /app/backend /app/data /app/web/dist
WORKDIR /app/backend
COPY backend/pyproject.toml backend/uv.lock ./
RUN uv sync --locked --no-dev --no-install-project
COPY backend/ ./
COPY --from=web-build /build/dist /app/web/dist
RUN chown -R user:user /app
USER user
EXPOSE 7860
CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-7860}"]

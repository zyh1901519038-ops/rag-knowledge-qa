FROM node:22-slim AS web-build
WORKDIR /build
COPY web/package.json web/package-lock.json ./
RUN npm ci
COPY web/ ./
RUN npm run build

FROM python:3.12-slim
COPY --from=ghcr.io/astral-sh/uv:0.12.18 /uv /usr/local/bin/uv
ENV PATH="/app/backend/.venv/bin:$PATH" \
    PUBLIC_DEMO_MODE=true \
    PYTHONUNBUFFERED=1 \
    UV_PYTHON_DOWNLOADS=never
WORKDIR /app/backend
COPY backend/pyproject.toml backend/uv.lock ./
RUN uv sync --locked --no-dev --no-install-project \
    && useradd --create-home --uid 1000 appuser \
    && install -d -o appuser -g appuser /app/backend/data
COPY backend/ ./
COPY --from=web-build /build/dist /app/web/dist
USER appuser
EXPOSE 7860
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "7860"]

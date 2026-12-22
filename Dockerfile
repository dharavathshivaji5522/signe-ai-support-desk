# Backend image for Signe Support Agents (FastAPI + OpenAI Agents SDK)
FROM python:3.13-slim

COPY --from=ghcr.io/astral-sh/uv:latest /uv /bin/uv
ENV UV_PYTHON=/usr/local/bin/python3 \
    UV_PYTHON_DOWNLOADS=never \
    UV_COMPILE_BYTECODE=1 \
    SIGNE_DB_PATH=/data/signe.db \
    PYTHONUNBUFFERED=1

WORKDIR /app
COPY python-backend/pyproject.toml python-backend/uv.lock ./
RUN uv sync --locked --no-dev --no-install-project

COPY python-backend/ .
RUN mkdir -p /data

EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8000/health')"
CMD ["uv", "run", "--no-dev", "--no-sync", "uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000"]

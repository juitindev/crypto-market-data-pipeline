# syntax=docker/dockerfile:1.6
# Multi-stage build keeps the runtime image free of build toolchains.

FROM python:3.11-slim AS builder

WORKDIR /app

RUN apt-get update \
    && apt-get install -y --no-install-recommends build-essential \
    && rm -rf /var/lib/apt/lists/*

COPY pyproject.toml README.md ./
COPY src ./src

RUN pip install --no-cache-dir --upgrade pip \
    && pip install --no-cache-dir --prefix=/install .


FROM python:3.11-slim AS runtime

WORKDIR /app

RUN useradd --create-home --uid 1000 app

COPY --from=builder /install /usr/local
COPY src ./src

ENV PYTHONPATH=/app/src \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

USER app

# No long-running default process — this is a library image. Override at run.
CMD ["python", "-c", "import market_pipeline; print('market_pipeline ready')"]

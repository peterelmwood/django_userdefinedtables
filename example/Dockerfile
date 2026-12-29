# syntax=docker/dockerfile:1.3
FROM ghcr.io/astral-sh/uv:0.12.15 AS uv

### STAGE 1
FROM python:3.15-slim AS base

WORKDIR /install

COPY --from=uv /uv /usr/local/bin/

ENV UV_PROJECT_ENVIRONMENT=/opt/venv

COPY ./pyproject.toml ./uv.lock ./

RUN uv sync --locked

### STAGE 2
FROM base AS final

ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1

WORKDIR /code

COPY --from=base /opt/venv /opt/venv
COPY . .

ENV PATH=/opt/venv/bin:$PATH

ENTRYPOINT [ "./entrypoint.py" ]

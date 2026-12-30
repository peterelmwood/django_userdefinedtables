# syntax=docker/dockerfile:1.3@sha256:42399d4635eddd7a9b8a24be879d2f9a930d0ed040a61324cfdf59ef1357b3b2
FROM ghcr.io/astral-sh/uv:0.12.15@sha256:62f8c047d0a0e9ece6b53fc63df902585a67a47a7f318ddec4a37db586edc8e3 AS uv

### STAGE 1
FROM python:3.15.3-slim@sha256:0f67aa500f18586fe4e9bb124c4431661e28e5254fddab76027fc8b8fc751b8a AS base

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

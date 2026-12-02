# The Platform API's image. Build from services/api.
FROM ghcr.io/astral-sh/uv:0.13.12@sha256:9a080616fc96583cc7014041433121eec66b0e00d255a25b4d9ba81397716fbb AS uv

# Layers, from the one that changes least: the Python dependencies (the same layer, with
# the same digest, until uv.lock changes), then our code, then the project itself.
FROM python:3.12-slim-trixie@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016 AS deps
COPY --from=uv /uv /usr/local/bin/uv
WORKDIR /srv/services/api
ENV UV_PYTHON_DOWNLOADS=never UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy
COPY pyproject.toml uv.lock README.md ./
RUN uv sync --frozen --no-dev --no-install-project

FROM python:3.12-slim-trixie@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016
RUN useradd --uid 10001 --create-home app
WORKDIR /srv/services/api
COPY --from=deps /srv/services/api/.venv ./.venv
# Our code and config: whatever .dockerignore lets through.
COPY . .
# Installs only the project into the venv above (every dependency is already there).
RUN --mount=type=bind,from=uv,source=/uv,target=/usr/local/bin/uv \
    UV_PYTHON_DOWNLOADS=never UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_NO_CACHE=1 \
    uv sync --frozen --no-dev --offline
ENV PATH=/srv/services/api/.venv/bin:$PATH PYTHONUNBUFFERED=1
USER app
# Behind Caddy, which replaces any X-Forwarded-For a client sends: rate limits use the
# real address. Nothing else may reach this port.
CMD ["uvicorn", "--factory", "platform_api.app:create_app", "--host", "0.0.0.0", \
     "--port", "8000", "--proxy-headers", "--forwarded-allow-ips", "*"]

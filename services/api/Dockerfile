# The Platform API's image. Build from services/api.
FROM ghcr.io/astral-sh/uv:0.12.24@sha256:3af4716e991d6956a41e573eab705d0ee08500cd829ed30293eb8472f372c65a AS uv

FROM python:3.15-slim-trixie@sha256:08a4c22c92b79ec821a7ad49768480039ee5b7accac3955228e75366e30abc8e AS build
COPY --from=uv /uv /usr/local/bin/uv
WORKDIR /srv/services/api
ENV UV_PYTHON_DOWNLOADS=never UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy
COPY pyproject.toml uv.lock README.md ./
RUN uv sync --frozen --no-dev --no-install-project
COPY . .
RUN uv sync --frozen --no-dev

FROM python:3.15-slim-trixie@sha256:08a4c22c92b79ec821a7ad49768480039ee5b7accac3955228e75366e30abc8e
RUN useradd --uid 10001 --create-home app
WORKDIR /srv/services/api
COPY --from=build /srv/services/api /srv/services/api
ENV PATH=/srv/services/api/.venv/bin:$PATH PYTHONUNBUFFERED=1
USER app
# Behind Caddy, which replaces any X-Forwarded-For a client sends: rate limits use the
# real address. Nothing else may reach this port.
CMD ["uvicorn", "--factory", "platform_api.app:create_app", "--host", "0.0.0.0", \
     "--port", "8000", "--proxy-headers", "--forwarded-allow-ips", "*"]

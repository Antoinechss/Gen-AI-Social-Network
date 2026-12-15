# The agents' image: worker, admin tool, and the one-off commands (migrations, schedules,
# personas, media, backups). Build from services/agents.
FROM ghcr.io/astral-sh/uv:0.13.12@sha256:9a080616fc96583cc7014041433121eec66b0e00d255a25b4d9ba81397716fbb AS uv

# Layers, from the one that changes least: the Python dependencies (the same layer, with
# the same digest, until uv.lock changes: the registry and the server keep and pull it
# once), the embedding model, then our code, then the project itself, which is a few small files.
FROM python:3.12-slim-trixie@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016 AS deps
COPY --from=uv /uv /usr/local/bin/uv
# The repo's layout: the code finds its config and personas relative to its own folder.
WORKDIR /srv/services/agents
ENV UV_PYTHON_DOWNLOADS=never UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy
COPY pyproject.toml uv.lock README.md ./
RUN uv sync --frozen --no-dev --no-install-project

# The local embedding model (ADR 0024), bundled so nothing is downloaded at run time. This
# stage needs our code to fetch and check it, so it runs again when the code changes, but
# only the files reach the image: the same files (timestamps zeroed) make the same layer.
FROM deps AS models
COPY . .
ENV GENAI_EMBEDDER_CACHE_DIR=/opt/models
RUN uv sync --frozen --no-dev \
 && .venv/bin/python -m genai_social.llm.local_embedder \
 && chmod -R a+rX /opt/models \
 && find /opt/models -exec touch -h -d @0 {} +

FROM python:3.12-slim-trixie@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016
# ffmpeg looks at media; postgresql-client-17 dumps and restores the databases.
RUN apt-get update \
 && apt-get install -y --no-install-recommends ffmpeg postgresql-client-17 \
 && rm -rf /var/lib/apt/lists/* \
 && useradd --uid 10001 --create-home app \
 && install -d -o app -g app /data /data/assets /data/media-cache /data/spawn
WORKDIR /srv/services/agents
COPY --from=deps /srv/services/agents/.venv ./.venv
COPY --from=models /opt/models /opt/models
# Our code and config: whatever .dockerignore lets through.
COPY . .
# Installs only the project into the venv above (every dependency is already there).
RUN --mount=type=bind,from=uv,source=/uv,target=/usr/local/bin/uv \
    UV_PYTHON_DOWNLOADS=never UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_NO_CACHE=1 \
    uv sync --frozen --no-dev --offline
# "true" only for images built from main: their personas/ folder is main's.
ARG FROM_MAIN=false
ENV PATH=/srv/services/agents/.venv/bin:$PATH \
    PYTHONUNBUFFERED=1 \
    GENAI_EMBEDDER_CACHE_DIR=/opt/models \
    GENAI_ASSETS_DIR=/data/assets \
    GENAI_MEDIA_CACHE_DIR=/data/media-cache \
    GENAI_SPAWN_DIR=/data/spawn \
    GENAI_PERSONAS_FROM_RELEASE=$FROM_MAIN
USER app
CMD ["python", "-m", "genai_social.agents.workflows.worker"]

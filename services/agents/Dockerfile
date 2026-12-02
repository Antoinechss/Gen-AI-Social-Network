# The agents' image: worker, admin tool, and the one-off commands (migrations, schedules,
# personas, media, backups). Build from services/agents.
FROM ghcr.io/astral-sh/uv:0.13.12@sha256:9a080616fc96583cc7014041433121eec66b0e00d255a25b4d9ba81397716fbb AS uv

FROM python:3.12-slim-trixie@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016 AS build
COPY --from=uv /uv /usr/local/bin/uv
# The repo's layout: the code finds its config and personas relative to its own folder.
WORKDIR /srv/services/agents
ENV UV_PYTHON_DOWNLOADS=never UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy
COPY pyproject.toml uv.lock README.md ./
RUN uv sync --frozen --no-dev --no-install-project
COPY . .
RUN uv sync --frozen --no-dev
# The local embedding model (ADR 0023), bundled so nothing is downloaded at run time.
ENV GENAI_EMBEDDER_CACHE_DIR=/opt/models
RUN .venv/bin/python -c "import os; from fastembed import TextEmbedding; \
TextEmbedding('BAAI/bge-small-en-v1.5', cache_dir=os.environ['GENAI_EMBEDDER_CACHE_DIR'])" \
 && chmod -R a+rX /opt/models

FROM python:3.12-slim-trixie@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016
# ffmpeg looks at media; postgresql-client-17 dumps and restores the databases.
RUN apt-get update \
 && apt-get install -y --no-install-recommends ffmpeg postgresql-client-17 \
 && rm -rf /var/lib/apt/lists/* \
 && useradd --uid 10001 --create-home app \
 && install -d -o app -g app /data /data/assets /data/media-cache
WORKDIR /srv/services/agents
COPY --from=build /srv/services/agents /srv/services/agents
COPY --from=build /opt/models /opt/models
# "true" only for images built from main: their personas/ folder is main's.
ARG FROM_MAIN=false
ENV PATH=/srv/services/agents/.venv/bin:$PATH \
    PYTHONUNBUFFERED=1 \
    GENAI_EMBEDDER_CACHE_DIR=/opt/models \
    GENAI_ASSETS_DIR=/data/assets \
    GENAI_MEDIA_CACHE_DIR=/data/media-cache \
    GENAI_PERSONAS_FROM_RELEASE=$FROM_MAIN
USER app
CMD ["python", "-m", "genai_social.agents.workflows.worker"]

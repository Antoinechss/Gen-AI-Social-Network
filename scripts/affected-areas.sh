#!/usr/bin/env bash
# Reads changed file paths (one per line) and prints the areas to check, one per line:
# agents, api, contracts, mobile, images, repo. Used by CI (checks.yml) and the pre-commit hook.
# `images` no longer starts a job (pull requests don't build images, see checks.yml); it is
# kept for the hook.
set -euo pipefail

areas=""
add() {
  local area
  for area in "$@"; do
    case " $areas " in *" $area "*) ;; *) areas="$areas $area" ;; esac
  done
}

while IFS= read -r path; do
  case "$path" in
    # What decides which checks run: run them all.
    scripts/affected-areas.sh | .github/workflows/checks.yml) add agents api contracts mobile images repo ;;
    # What goes into the images, and what runs them on the server.
    services/agents/Dockerfile | services/agents/.dockerignore) add images repo ;;
    services/api/Dockerfile | services/api/.dockerignore) add images repo ;;
    services/agents/pyproject.toml | services/agents/uv.lock) add agents images ;;
    services/api/pyproject.toml | services/api/uv.lock) add api images ;;
    docker-compose.alpha.yml | alpha.env.example | deploy/* | scripts/alpha/*) add repo ;;
    .github/dependabot.yml) add repo ;;
    .github/workflows/images.yml) add images repo ;;
    docker-compose.yml) add agents api ;;
    # The API's tests use a database migrated by services/agents.
    services/agents/migrations/* | services/agents/src/genai_social/db/*) add agents api ;;
    services/agents/*) add agents ;;
    services/api/*) add api ;;
    # The tests of both services install ffmpeg with it.
    scripts/ci-install-ffmpeg.sh) add agents api repo ;;
    # The agents' tests run against this storage server.
    scripts/s3/*) add agents repo ;;
    contracts/openapi/*) add contracts api mobile ;;
    contracts/*) add contracts ;;
    apps/mobile/*) add mobile ;;
    .github/workflows/ci.yml) add agents repo ;;
    .github/workflows/api.yml) add api repo ;;
    .github/workflows/contracts.yml) add contracts repo ;;
    .github/workflows/mobile.yml) add mobile repo ;;
    scripts/* | .githooks/* | .github/* | .claude/* | e2e/*) add repo ;;
  esac
done

for area in $areas; do echo "$area"; done

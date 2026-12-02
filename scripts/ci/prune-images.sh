#!/usr/bin/env bash
# Keeps the newest versions of one of our images on GHCR (2 by default: the one that runs
# and the one `deploy.sh rollback` goes back to) and deletes the older ones, so that the
# packages stay under the storage quota. Run by images.yml after a push to main.
#
#   OWNER=<github owner> GH_TOKEN=... scripts/ci/prune-images.sh genial-agents
#
# KEEP=<n> changes how many are kept. DRY_RUN=1 only prints what it would delete.
# VERSIONS_FILE=<file> reads "created_at<TAB>id<TAB>number of tags" lines instead of asking
# GitHub (tests).
# Every version is one tagged manifest (images.yml builds without attestations), so
# deleting an old version never breaks a newer one. Only tagged versions count towards what
# is kept; an untagged one (an image whose tag moved when a commit was built again) is
# deleted. Prints ids only. The endpoints are the user's: an organisation would use
# /orgs/<owner>/... instead.
#
# deploy.sh keeps the images of the current and previous releases on the server, so a
# rollback needs nothing from here.
set -euo pipefail

package="${1:?usage: prune-images.sh <package name>}"
keep="${KEEP:-2}"
owner="${OWNER:-}"
case "$keep" in '' | *[!0-9]* | 0) echo "KEEP must be a number of 1 or more" >&2; exit 2 ;; esac

versions="$(mktemp)"
trap 'rm -f "$versions"' EXIT
if [ -n "${VERSIONS_FILE:-}" ]; then
  cat "$VERSIONS_FILE" > "$versions"
else
  : "${owner:?OWNER is required}"
  gh api --paginate "/users/$owner/packages/container/$package/versions?per_page=100" \
    --jq '.[] | [.created_at, .id, (.metadata.container.tags | length)] | @tsv' > "$versions"
fi

# Newest first (ISO dates sort as text). The third column is the number of tags: a line
# without one counts as tagged.
tagged="$(sort -r "$versions" | awk -F'\t' '$3 == "" || $3 > 0')"
untagged="$(awk -F'\t' '$3 != "" && $3 == 0' "$versions")"
total="$(printf '%s' "$tagged" | grep -c . || true)"
old=""
if [ "$total" -gt "$keep" ]; then
  old="$(printf '%s\n' "$tagged" | tail -n +"$((keep + 1))" | cut -f2)"
fi
old="$old
$(printf '%s' "$untagged" | cut -f2)"
if [ -z "$(printf '%s' "$old" | tr -d '[:space:]')" ]; then
  echo "$package: $total tagged version(s), nothing to delete"
  exit 0
fi

for id in $old; do
  case "$id" in '' | *[!0-9]*) echo "unexpected id, stopping" >&2; exit 1 ;; esac
  if [ -n "${DRY_RUN:-}" ]; then
    echo "$package: would delete version $id"
  else
    gh api --method DELETE "/users/$owner/packages/container/$package/versions/$id" > /dev/null
    echo "$package: deleted version $id"
  fi
done

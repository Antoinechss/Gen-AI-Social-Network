#!/usr/bin/env bash
# Creates the GitHub Project board, with its columns, and adds every open issue to it.
# Safe to run again: it reuses the board and leaves the columns alone if they're right.
# Needs a permission that gh doesn't have by default: gh auth refresh -s project
set -euo pipefail

TITLE="GENiaL"
COLUMNS="Backlog,Ready,In progress,Review,Done"

fail() {
  echo "github-board: $*" >&2
  exit 1
}

repo="$(gh repo view --json nameWithOwner --jq .nameWithOwner)"
owner="${repo%%/*}"
projects="$(gh project list --owner "$owner" --limit 100 --format json)" ||
  fail "gh needs the project permission: run gh auth refresh -s project"

find_project() {
  jq -r --arg title "$TITLE" '[.projects[] | select(.title == $title)][0].number // empty'
}
number="$(printf '%s' "$projects" | find_project)"
if [ -z "$number" ]; then
  number="$(gh project create --owner "$owner" --title "$TITLE" --format json | jq -r .number)"
  gh project link "$number" --owner "$owner" --repo "$repo" >/dev/null
  echo "Created the board."
fi

status="$(gh project field-list "$number" --owner "$owner" --format json |
  jq -c '[.fields[] | select(.name == "Status")][0]')"
columns="$(printf '%s' "$status" | jq -r '[.options[].name] | join(",")')"
items="$(gh project item-list "$number" --owner "$owner" --limit 1000 --format json)"
if [ "$columns" != "$COLUMNS" ]; then
  # Replacing the columns clears the one each item is in.
  [ "$(printf '%s' "$items" | jq '.items | length')" -eq 0 ] ||
    fail "the board has items and other columns ($columns): change them on GitHub"
  jq -n --arg field "$(printf '%s' "$status" | jq -r .id)" --arg columns "$COLUMNS" '{
    query: "mutation($field: ID!, $options: [ProjectV2SingleSelectFieldOptionInput!]) {
      updateProjectV2Field(input: {fieldId: $field, singleSelectOptions: $options}) {
        projectV2Field { ... on ProjectV2SingleSelectField { id } } } }",
    variables: {
      field: $field,
      options: [$columns | split(",")[] | {name: ., color: "GRAY", description: ""}]
    }
  }' | gh api graphql --input - >/dev/null
  echo "Set the columns: $COLUMNS"
fi

project_id="$(gh project view "$number" --owner "$owner" --format json | jq -r .id)"
status="$(gh project field-list "$number" --owner "$owner" --format json |
  jq -c '[.fields[] | select(.name == "Status")][0]')"
field_id="$(printf '%s' "$status" | jq -r .id)"
backlog="$(printf '%s' "$status" | jq -r '.options[] | select(.name == "Backlog") | .id')"

gh issue list --repo "$repo" --state open --limit 1000 --json url --jq '.[].url' |
  while IFS= read -r url; do
    if printf '%s' "$items" | jq -e --arg url "$url" 'any(.items[]; .content.url == $url)' >/dev/null; then
      continue
    fi
    item="$(gh project item-add "$number" --owner "$owner" --url "$url" --format json | jq -r .id)"
    gh project item-edit --id "$item" --project-id "$project_id" \
      --field-id "$field_id" --single-select-option-id "$backlog" >/dev/null
    echo "Added to Backlog: $url"
  done
echo "Board: $(gh project view "$number" --owner "$owner" --format json | jq -r .url)"

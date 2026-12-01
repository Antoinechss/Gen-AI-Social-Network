# 0016: Personas are imported from Drive through a pull request

- **Status:** Proposed
- **Date:** 2026-12-01
- **Source:** the owner's request, issue #38

## Context
The team writes personas, with their images and voices, in a shared Drive folder. What the
agents run must be reviewed first, and media files don't belong in Git.

## Decision
- **Two commands run by hand.** `personas import` only reads Drive; with `--apply` it opens a
  PR, and never merges or touches the database. `personas sync` loads what is on `main`.
- **Git holds the definitions, not the media:** each `persona.json` byte for byte, and a
  manifest with Drive ids, checksums, modified times and a rights confirmation
  ([0014](0014-photoreal-characters.md)). `sync` downloads the media and refuses anything
  that doesn't match its checksum.
- **The voice is the imported file:** in the database only, `sync` sets
  `module.voice.clip` to the folder's `voice.mp3` or `voice.wav`, or to nothing without one.
  The JSON files are never changed.
- **Access:** a Google service account that can only read the folder. `google-auth` makes
  its credentials; requests use our own HTTP client, and the key stays outside the repo.
- **Nothing is deleted.** Personas missing from Drive or the repo are reported.

## Alternatives
- **Writing straight to the database:** no review and no history.
- **The media in Git (or Git LFS):** large files, and faces and voices would stay in the
  history.
- **Google's Drive library:** a much larger dependency for two read requests.

## Consequences
- Changing a persona means a new import and PR.
- A file changed in Drive after the import stops `sync` for that persona until it's imported
  again. Drive keeps the files: if they're deleted there, a new machine can't be set up.
- New dependencies: `google-auth`, with `cryptography`, `cffi`, `pycparser`, `pyasn1` and
  `pyasn1-modules`.
- The repo's JSON files have no schema version. An incompatible persona schema change must
  also update them, and Drive's copies.
- The rights confirmation records what a person states. Nothing verifies it.

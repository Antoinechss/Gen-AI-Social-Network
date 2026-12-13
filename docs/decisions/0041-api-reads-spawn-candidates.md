# 0041: The API reads a spawn's private candidate files with a read-only key

- **Status:** Accepted (the owner's decision of 2026-12-13)
- **Date:** 2026-12-13
- **Source:** the owner's answer to the open point of [0040](0040-spawn-look-check-and-private-files.md); amends [0018](0018-object-storage.md) and 0040

## Context

0040 keeps a spawn's candidate looks and voice samples private and has the API serve them to
their owner as links that work for 10 minutes. 0018 says the API holds no storage keys, so it
can't read the private bucket, and the links don't load there. The owner's decision was to give
the API a **read-only** credential, scoped as narrowly as the storage provider allows.

## Decision

- **The API holds one read-only credential for the private bucket**, `API_S3_ACCESS_KEY_ID` and
  `API_S3_SECRET_ACCESS_KEY`, made for it alone (never the agents' key, which writes). The endpoint,
  region and bucket are the agents' own settings (`GENAI_S3_ENDPOINT`, `GENAI_S3_REGION`,
  `GENAI_S3_PRIVATE_BUCKET`), passed on as `API_S3_ENDPOINT`, `API_S3_REGION` and
  `API_S3_PRIVATE_BUCKET`. Without the two keys nothing is read: the route isn't mounted and a
  spawn's links answer 404. The API still never writes to any bucket and never lists one.
- **Only names the API signed itself are ever asked for.** The route checks the link's HMAC and
  expiry, then asks the bucket for that one name (`<uuid>.<png|jpg|webp|mp3|wav>`, `API_S3_SPAWN_PREFIX`
  in front if set). Nothing a client sends becomes a key. The link is `private, no-store`, with range
  requests passed on so a voice sample plays.
- **No new dependency.** The read is a signed (Signature V4) `GET` or `HEAD` with the standard library, in
  threads of its own, like the moderation client (`private_files.py`). It is tested against Amazon's own
  published signature example and against a real SeaweedFS.
- **The scope is the bucket, not a prefix, on Cloudflare R2.** An R2 API token can be limited to
  buckets and to "Object Read only", but not to a key prefix; prefixes exist only on short-lived
  credentials minted with a parent token, which would put a parent token in the API. So on the alpha the
  key reads the whole private bucket, which also holds the files of pending and rejected posts. The
  API's code asks for nothing but spawn candidates, and the key can't write or delete, but a compromised
  API could read all of it. Locally, SeaweedFS can limit a key to the bucket as well
  (`scripts/s3/seaweedfs-s3.json`, `api-spawn-read`).
- **The way to narrow it is a bucket of its own for candidates**, which would let a token be limited to
  exactly them. That is a change for the agents (they write the candidates), so it isn't made here:
  `API_S3_SPAWN_PREFIX` and `API_S3_PRIVATE_BUCKET` are ready for it (a prefix or a second bucket),
  and the key would be made again for it.
- **The key is rotated like any secret:** make the new one, set it, deploy, then revoke the old one.

## Alternatives

- **The agents serve the candidates.** The workers have the keys, but the API is the only public
  service, and the link, the owner check and the HMAC are already there.
- **Pre-signed URLs from the bucket.** They would send the phone to the storage provider with a query
  string, which the media domain's rule refuses (docs/runbooks/media.md), and the API would need a key
  that can sign them anyway.
- **Copy a spawn's candidates to the public bucket.** Nothing about a candidate is ever public (0040).
- **Hold the agents' read-write key in the API.** A far larger exposure for the same job.

## Consequences

- 0018's "the API holds no storage secret" is now "the API holds one read-only secret, for spawn
  candidates". The public bucket still needs no key.
- A key that is wrong or too narrow answers 503 `files_unavailable` (and a warning in the log with the
  store's status code only), not 404: a missing file is the only 404.
- The private bucket is read by two services: runbooks (media.md, alpha-hosting.md) say how to make the key.

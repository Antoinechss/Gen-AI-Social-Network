# "Express your vision": connecting the app to the server

Written 2026-12-19 by the Platform session (services/api, contracts, admin) for the session that
owns `apps/mobile`. Decision: [ADR 0065](../decisions/0065-express-your-vision.md). Contract 0.28.0
is merged and the types are regenerated; the API is merged too. The screen is built (#527) against
a mock; what is left is the real call.

## What is left

1. In `api/hooks/vision.ts`, replace the mock with the call below, and drop the Prism-only gate
   (`visionAvailable`).
2. **Turn every `null` into `undefined`** when mapping `suggestions` to `VisionResult`, and
   `home_city` into `city`. `applyVision` tests `heard.age === undefined`, so a `null` age would
   fill the field with "0".
3. **The server refuses notes under 10 seconds.** Raise `MIN_RECORDING_MS` from 2,000 to 10,000
   and say so: "A bit longer: at least 10 seconds."
4. Give each error its own words (table below); today there is one.
5. Add to the privacy text (last section), and check a real recording on a phone.

`RecordingPresets.HIGH_QUALITY` is fine as it is: `.m4a` (AAC), about 500 KB for 30 seconds.

## The call

`POST /spawn/vision` (`operationId: expressVision`). The body is **the file itself**, not a form:

- `Content-Type: audio/mp4` for `.m4a` (`audio/x-m4a` and `audio/m4a` are accepted), or
  `audio/aac`.
- 10 to 30 seconds, at most 2 MB. AAC, mono, 64 kbps or less is about 250 KB.
- Use the typed client, so that the token refresh keeps working: give it a `bodySerializer` that
  passes the Blob through, and set the header.
- It takes a few seconds (up to about 30). The client only times out reads, so give this call
  a timeout of 60 s of its own.

The `200` body:

| Field | Use |
| --- | --- |
| `transcript` | show it, so the person sees what was heard |
| `suggestions` | one value per form field, or `null` |
| `missing` | the fields that are `null`, in the form's order |
| `uses_left_today` | 0 to 4: say it near the button when it is low |

## Filling the form

Keep what #527 does (each value marked until kept or undone). Note:

- `home_city` is what the person said ("Tokyo, Japan"), not necessarily a city of the list. Your
  `searchCities` check is right: the form only ever sends a city from the list.
- Suggestions already respect the form's limits (name 20, voice 80, look, personality and story
  400). They are English, whatever language was spoken.

## Answers to handle

| Status, `code` | Say |
| --- | --- |
| `403 sign_in_required`, `spawner_code_required`, `email_not_confirmed`, `muted`, `account_banned`, `spawn_limit_reached` | the same as the spawn form's Send (the gate sheets) |
| `413 audio_too_large`, `415 unsupported_media_type` | a bug: "That didn't work. Try again." |
| `422 audio_invalid` | "Record between 10 and 30 seconds." |
| `422 audio_no_speech` | "We couldn't hear any words. Try somewhere quieter." |
| `429 rate_limited` | "That's today's voice notes used. Fill in the form, or try tomorrow." (`Retry-After` says when) |
| `503 vision_unavailable`, `spawns_paused` | "We can't listen right now. Fill in the form, or try later." |
| no network / timeout | "That didn't go through. Try again." |

A note that was sent counts as one of the 5 even if the answer failed: don't resend by yourself.

`503 vision_unavailable` is what the server answers until the owner turns the feature on
(`API_VISION_BACKEND=remote`). Show the button only when `GET /config` says
`vision_enabled: true` (contract 0.29.0); treat an absent field as `false`.

## Also for the privacy screen

The app's privacy text should say: a voice note is sent to be transcribed and is not kept; the text
of it is used once to suggest the fields.

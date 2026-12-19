# "Express your vision": the screen to build

Written 2026-12-19 by the Platform session (services/api, contracts, admin) for the session that
owns `apps/mobile`. Decision: [ADR 0063](../decisions/0063-express-your-vision.md). Contract 0.28.0
is merged and the types are regenerated; the API is merged too. **Nothing in the app is done yet.**

## What it is

On the spawn form, one button: the person says who they imagine, and the fields fill themselves.
They read, edit and send the form as today. Nothing is created by the voice note.

## One thing to ask the owner first

Recording needs a package the app doesn't have, **`expo-audio`** (SDK 58), and a microphone line in
`app.json` (`NSMicrophoneUsageDescription`, Android `RECORD_AUDIO`; the config plugin sets both). A
new dependency needs the owner's go. Check that it works in Expo Go, which the testers use. Sending
the file needs nothing new (`expo-file-system` is there).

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

- **Only fill empty fields.** Never overwrite something typed: if a field already has text and a
  suggestion, keep the typed one (or ask once, for all of them).
- `home_city` is what the person said ("Tokyo, Japan"). Run it through `searchCities`: if the first
  match's label is the same text, pick it; otherwise put the text in the city search box so they
  choose. The form only ever sends a city from the list.
- `gender` selects the button; `age` is a number.
- Suggestions already respect the form's limits (name 20, voice 80, look, personality and story
  400). They are English, whatever language was spoken.
- Point at what is left to fill (`missing`), quietly.
- Never fill the confirmation checkbox. Saving the draft works as today.

## Recording

- A short line before the first time: "Say who they are: name, age, look, character, how they
  talk, where they live, how their story starts." And: "We don't keep the recording."
- Record, a visible 30 s countdown, stop by hand or at 30 s. Under 10 s, don't send: say "A bit
  longer: at least 10 seconds."
- Ask for the microphone when the button is tapped, not before. If refused, say how to allow it in
  Settings; the form works without.
- **Delete the file from the phone** once the answer (or the error) has come back.
- Cancel must be possible while recording and while waiting.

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
(`API_VISION_BACKEND=remote`), so hiding the button on the first such answer of a session is fine.

## Also for the privacy screen

The app's privacy text should say: a voice note is sent to be transcribed and is not kept; the text
of it is used once to suggest the fields.

# 0033: The raw look is put on generated media by code

Status: Accepted. Amends 0032 (point 2).

## Context

0032 asked the image and video models for a raw phone-camera look, in the prompt and in what to
avoid. The first test images were still glossy and warm-graded: prompts don't move this image
model much.

## Decision

Code finishes every generated file before it is saved, so the media critique judges what will be
published (`media/raw_look.py`, called when a job's file is stored):

- **Photos** (Pillow): a small tilt and crop, slightly lower contrast and saturation, a slight
  softness, sensor-like grain, and a JPEG recompression. Same format and size.
- **Videos** (ffmpeg): the same idea, with moving grain, `eq` and a light Gaussian blur,
  re-encoded as H.264 (capped at 6 Mbit/s); the sound is copied untouched.
- **Subtle and repeatable.** The strength (grain, colour, softness, JPEG quality) comes from
  the genial, like their phone; the tilt, crop and grain pattern from the genial and the file. The
  same file made again gives the same result.
- **Never a reason to lose media already paid for:** if it fails, the file stays as the model made
  it, and a warning is logged.

It is local and free. Pillow was already installed (through fastembed); it is now a direct
dependency. ffmpeg is already in the image.

## Consequences

A 30 s video takes about 12 s of CPU more. Imported media and persona files are not touched.

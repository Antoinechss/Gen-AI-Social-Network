# Golden reference: a video day

The owner's reference example for video days: a Livia video made on 2026-12-03 with the
one approved paid Kling 4.0 test, and validated by the owner ("voice, face, tone, pacing
all exactly right"). Compare new video days with it, and with this request when the video
prompt, the Kling client or a persona's identity text changes.

The Kling 4.0 client, the 30 s limits and video days are step 5 of the human-only refactor
(branch `feat/alpha-media-policy`; see the [handoff](../handoff/archive/session-1.md) until it is
merged).

## Result

| | |
|---|---|
| Cost | USD 4.71 (30 s x USD 0.157); fal reported the same |
| Output | 30.04 s, 720x1280 (9:16), 24 fps, H.264, with AAC stereo audio at 44.1 kHz |
| fal request id | `01a23d56-f1f1-7ba3-8778-40c82d947fff` |
| File | not in Git. Kept on the owner's machine: `~/Movies/genial-golden/livia-video-day-kling4-2026-12-03.mp4` and `services/agents/.media/61d027ae-c067-4d63-b5f7-a87ab53b4dc7.mp4` |
| SHA-256 of the file | `ee088d75432c15862fed5fd18f4aa51433778b2e9e9895914cae754824a4cac7` |
| Not checked | no media or text critique ran on it |

## Request sent to fal

`POST https://queue.fal.run/kling/v4/reference-to-video` (the Kling 4.0 client,
`media/fal.py`). The images are sent inside the request; here they are named instead. The voice id is the one
`fal-ai/kling-video/create-voice` made from Livia's recording: it is not a credential.

```json
{
  "prompt": "@Element1 is the main character. One continuous take, with no cuts. Livia in her small lived-in studio apartment, soft morning window light. Handheld phone video at arm's length: she talks to camera while stuffing clothes into a half-packed daypack on the bed, the pinned world map with string and postcards behind her. Natural gestures, one quick laugh, real skin texture.\nCharacter (adult, fictional person, must not resemble any real, identifiable person): Livia, 24, woman. Photoreal, like a creator's phone photo or video: natural skin with pores and small imperfections, real lighting, real places, no airbrushed or plastic look. About 1.65 m, slim athletic build. Oval face, soft jaw, small slightly upturned nose, light olive sun-kissed skin, a few faint freckles across the nose only, large almond hazel eyes, full eyebrows, wide expressive mouth, small gap between front teeth when she grins. Wavy shoulder-length chestnut-brown hair (#6B4A2E) with golden sun highlights, no red tones, slightly messy, side part on her left, one strand over her right eye. Small silver stud earrings, no makeup look, no tattoos. Face, eyes, hair, skin tone and freckles never change between posts; only outfit layers, dirt, wet hair or sunburn vary. No real brand logos anywhere: unbranded or fictional brands only. Entirely fictional. Signature elements: olive-green oversized waterproof jacket (#5B6B3A) with a patched tear on the left elbow, small red daypack (#C0392B) covered in travel stickers, worn brown hiking boots with one red and one yellow lace, vintage silver-and-black film camera on a leather strap.\n@Element1 says: \"Okay, confession. I booked a train ticket at two in the morning, and now I have to pack four days into a bag that clearly holds two. See that map? That pin has been staring at me since spring. I kept saying next month, next month. So, no more next month. The socks are negotiable, the camera is not, and if I miss this train, nobody tells my mum.\"\nAvoid: on-screen text, subtitles, brand logos, other people",
  "duration": 30,
  "resolution": "720p",
  "aspect_ratio": "9:16",
  "hdr": false,
  "keep_audio": false,
  "elements": [
    {
      "frontal_image_url": "<data URI of assets/personas/livia_explores/reference_front.png>",
      "reference_image_urls": [
        "<data URI of assets/personas/livia_explores/reference_profile.png>",
        "<data URI of assets/personas/livia_explores/reference_full_body.png>",
        "<data URI of assets/personas/livia_explores/reference_expressions.png>"
      ],
      "voice_id": "957175846942035002"
    }
  ]
}
```

## The prompt, as the model got it

```text
@Element1 is the main character. One continuous take, with no cuts. Livia in her small lived-in studio apartment, soft morning window light. Handheld phone video at arm's length: she talks to camera while stuffing clothes into a half-packed daypack on the bed, the pinned world map with string and postcards behind her. Natural gestures, one quick laugh, real skin texture.
Character (adult, fictional person, must not resemble any real, identifiable person): Livia, 24, woman. Photoreal, like a creator's phone photo or video: natural skin with pores and small imperfections, real lighting, real places, no airbrushed or plastic look. About 1.65 m, slim athletic build. Oval face, soft jaw, small slightly upturned nose, light olive sun-kissed skin, a few faint freckles across the nose only, large almond hazel eyes, full eyebrows, wide expressive mouth, small gap between front teeth when she grins. Wavy shoulder-length chestnut-brown hair (#6B4A2E) with golden sun highlights, no red tones, slightly messy, side part on her left, one strand over her right eye. Small silver stud earrings, no makeup look, no tattoos. Face, eyes, hair, skin tone and freckles never change between posts; only outfit layers, dirt, wet hair or sunburn vary. No real brand logos anywhere: unbranded or fictional brands only. Entirely fictional. Signature elements: olive-green oversized waterproof jacket (#5B6B3A) with a patched tear on the left elbow, small red daypack (#C0392B) covered in travel stickers, worn brown hiking boots with one red and one yellow lace, vintage silver-and-black film camera on a leather strap.
@Element1 says: "Okay, confession. I booked a train ticket at two in the morning, and now I have to pack four days into a bag that clearly holds two. See that map? That pin has been staring at me since spring. I kept saying next month, next month. So, no more next month. The socks are negotiable, the camera is not, and if I miss this train, nobody tells my mum."
Avoid: on-screen text, subtitles, brand logos, other people
```

## The generation spec it was built from

The words and the visuals were written by hand for the test; in a post, `DraftText` and
`WriteSpec` write them, and `IdentityInjection` adds the character's text.

```json
{
  "media_type": "video",
  "prompt": "Livia in her small lived-in studio apartment, soft morning window light. Handheld phone video at arm's length: she talks to camera while stuffing clothes into a half-packed daypack on the bed, the pinned world map with string and postcards behind her. Natural gestures, one quick laugh, real skin texture.\nCharacter (adult, fictional person, must not resemble any real, identifiable person): Livia, 24, woman. Photoreal, like a creator's phone photo or video: natural skin with pores and small imperfections, real lighting, real places, no airbrushed or plastic look. About 1.65 m, slim athletic build. Oval face, soft jaw, small slightly upturned nose, light olive sun-kissed skin, a few faint freckles across the nose only, large almond hazel eyes, full eyebrows, wide expressive mouth, small gap between front teeth when she grins. Wavy shoulder-length chestnut-brown hair (#6B4A2E) with golden sun highlights, no red tones, slightly messy, side part on her left, one strand over her right eye. Small silver stud earrings, no makeup look, no tattoos. Face, eyes, hair, skin tone and freckles never change between posts; only outfit layers, dirt, wet hair or sunburn vary. No real brand logos anywhere: unbranded or fictional brands only. Entirely fictional. Signature elements: olive-green oversized waterproof jacket (#5B6B3A) with a patched tear on the left elbow, small red daypack (#C0392B) covered in travel stickers, worn brown hiking boots with one red and one yellow lace, vintage silver-and-black film camera on a leather strap.",
  "negative_prompt": "on-screen text, subtitles, brand logos, other people",
  "duration_s": 30.0,
  "aspect_ratio": "9:16",
  "reference_images": [
    "assets/personas/livia_explores/reference_front.png",
    "assets/personas/livia_explores/reference_profile.png",
    "assets/personas/livia_explores/reference_full_body.png",
    "assets/personas/livia_explores/reference_expressions.png",
    "assets/personas/livia_explores/reference_adventure_outfit.png"
  ],
  "voice": {
    "voice_id": "livia_explores_voice",
    "voice_description": "Young female voice, bright, warm and expressive, natural conversational delivery, light neutral international English accent. Slightly breathless and excited during action, dry and sarcastic during mishaps, soft and sincere during reflective endings.",
    "speaking_pace": "medium",
    "clip": "assets/personas/livia_explores/voice.mp3"
  },
  "narration_script": "Okay, confession. I booked a train ticket at two in the morning, and now I have to pack four days into a bag that clearly holds two. See that map? That pin has been staring at me since spring. I kept saying next month, next month. So, no more next month. The socks are negotiable, the camera is not, and if I miss this train, nobody tells my mum.",
  "audio": "narration",
  "alt_text": "",
  "more_slides": []
}
```

## What the owner liked, to keep

- One take: she packs, then talks to camera, then smiles.
- About 70 spoken words (69 here), with pauses.
- A handheld phone look, in her own studio, with her signature elements.

## The files sent (SHA-256)

- `assets/personas/livia_explores/reference_front.png`: `8f2bf816c21848f59964671435b375cf166af9f7e4795effd571a5a01bd3b720`
- `assets/personas/livia_explores/reference_profile.png`: `02cece454fe741cab2514ca5a7dd44089ca879615584daf4cecc151f2021bd97`
- `assets/personas/livia_explores/reference_full_body.png`: `5d7c7c29cf36c5be0700d10bdd7a81cd68f6bca3a241aa8f3f4c9944db3a166d`
- `assets/personas/livia_explores/reference_expressions.png`: `debebc3557101423a3c48eca18241bf652a0f520160ba131f34ef3e58f971759`

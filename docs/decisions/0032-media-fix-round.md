# 0032: Photo posts of scenes, a raw look, and one second try for an image

Status: Accepted. Amends 0028 and 0029 (the media critique), 0019 (planning and canon). Amended by [0084](0084-a-photo-post-always-shows-the-genial.md) (a post always shows the genial).

## Context

The first posts of engine v2 (Dec 6 to 7) had the same problems: every image of a carousel
showed the genial, even those meant as a view or a detail (the character block and the
reference images were attached to every slide); the images and videos looked polished
(glossy skin, cinematic grading); the character's fixed traits drifted (hair colour, the
side of a watch) and the models made impossible bodies, fused objects and readable text; the
topics were serious; a beat could contradict canon and fail the post at the canon check; and
canon kept passing states ("has no idea which road to take").

## Decision

1. **How many images, and who is in each, is decided by code.** For a photo post,
   `photo_plan` (from the topic) says how many images it has (1, or a carousel of 3 or 4: left to
   itself, the model wrote one image) and whether the character is in each; every start of it has
   at least half of its images without the character, and the cover can be a scene. The
   model gets a framing of that kind for each image and sets `shows_person`; a different
   answer is sent back. Only an image with the character gets the character block
   (IdentityInjection) and the reference images (`Generate`); the others are made from
   the prompt alone (text to image), with "any person, face, hands or body parts" avoided.
   `Slide.shows_person` and `GenerationSpec.shows_person` default to true, so recorded
   specs decode and mean what they did. The FICTIONAL_PERSON check stays for every image
   that has the character or references.
2. **A raw look.** The photo and video style text asks for a raw phone-camera look. Code adds
   "cinematic lighting, glossy, HDR, smooth skin, beauty filter, CGI, 3D render, studio
   light, posed portrait" to a photo's negative prompt, only where the whole prompt still
   fits the limit (`reasoning/raw_look.py`). A video's last shot gets it only if it fits fal's 512
   characters (0031's amendment); the style text is the main push there.
3. **The media critique judges each image of a photo post.** Besides the safety checks, it
   lists per image the blocking problems: wrong identity traits (the character's description
   and signature elements are in the prompt), impossible anatomy, fused objects, extra
   fingers, readable text, a real brand's look-alike, a person in a scene. The face's
   likeness to the references stays a non-blocking note (0029).
4. **A second try, for photo posts only** (this amends "the media critique never
   regenerates or drops"). An image with a blocking problem is made once more, told what to
   avoid, at the cost of one image (cents), and judged alone. If it fails again, it is dropped; the
   post goes to review with the rest, and at least one image (if all fail, the cover stays,
   marked as blocking). The alt texts follow the images. The extra generation goes through
   PaidCalls like any other, under the step `MediaCritique`, so the Costs page shows it, and
   the critique notes say what was remade or dropped. Videos are never regenerated or dropped:
   their notes are for the admin, as before.
5. **Fun.** Planning is told to be light, with humour, mishaps and everyday randomness, and no
   posed portraits. Code, not the model, makes about 40 in 100 posts light slice-of-life
   moments (`is_light_day`, from the persona and how many posts it has made).
6. **Canon.** Extraction lists only lasting facts, and code drops any that describe a passing
   state (`TEMPORARY`). Planning checks the idea against canon before drafting
   (`PlanCanonCheck`, mid tier); a contradiction goes into the one new plan that planning may
   already ask for, as "rewrite the beat", so it no longer fails the post later. The check
   after drafting stays.

## Consequences

- A photo post can cost up to 4 more image generations if every image fails once. Videos are
  unchanged.
- Posts differ from each other more, and most carousels have a landscape, an object, food or
  an everyday moment.
- No migration, no workflow code and no settings change. The limits (at most 1 second try per
  image) are code.

## Amendment: each image is a required field

With the images as an optional list, the real model wrote only the cover, even when told twice to
write three, so a carousel failed at WriteSpec. A photo post's answer is now `PhotoSpec`,
`Carousel3` or `Carousel4`: one required field per image (`image_1` and so on), which structured
output can't skip. Code builds the spec from it and sets who is in each image from `photo_plan`;
the model no longer says it. Videos still answer `VisualSpec`.

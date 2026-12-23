# 0078. Real clips: short shots cut like a film scene, a frame check, portraits of who comes back

Status: accepted (2026-12-23), amended by [0079](0079-clip-qa.md) (speech to the end, one shot remade). Amends 0028 (a video is never made again), 0031 and 0057 (the shots and the silent
one), 0046 (how much of a video is speech), 0064 (videos are the big moments) and 0077 (what a video day's post is).

## Context

The owner watched the finals' videos: they read as animated pictures, not clips. A 25 s video was 3 to 5 shots of up
to 10 s, all sharing one setting, and the narration was cut at sentence ends, so each shot said one sentence. Side
characters looked different from one post to the next, because each post described them again. Then, from a
reference video the owner liked (its grammar and content, not its style): the big posts should feel like a moment of
a film genre, not a slice of daily life, and be cut in short shots of 2 to 4 seconds.

## Decision

1. **Video days are big moments.** On a video day the three candidates and the plan are told it: a scene like one
   from a film of its genre (romance, thriller, rivalry, a chase, a secret, a big night out), somewhere people dream
   of when the genial's life can take them there (the city at night, a rooftop, a fast vehicle, a party, a trip), an
   object or a mystery that carries it, tension shown in looks and gestures more than in words, and an ending on a
   question or a reveal. Photo days are told they can stay light. The format is decided before the candidates, so
   they know it (the video calendar is claimed once, as before).
2. **Short shots cut like a film scene.** 25 s in 7 or 8 shots of 2 to 4 s (config/media.toml; Kling 4.0's
   `multi_prompt` sets no number of shots, our schema allows 8). The owner first asked for 4 to 6, then for 2 to 4 s
   shots: 25 s needs at least 7 of those, so the later and more precise rule wins. The spec prompt asks for a mix of
   kinds (an establishing wide shot, a close detail of the object that carries the story, the action or a journey
   from A to B, an aerial or skyline shot when it fits, close-ups on faces and reactions, an ending on the tension or
   the reveal) and for movement where the scene calls for it, never a move forced on every shot. The shared `prompt`
   is what all the shots share (the day, the light, the mood); each shot says where it is. The silent shot (0057)
   lasts 3 to 4 s.
3. **One monologue across the shots.** The narration is written as one continuous monologue to the viewer, and code
   cuts it at the nearest pause (a comma or a sentence end, within two words of where the time falls), so a sentence
   runs on across a cut. It was cut at sentence ends within three words. Speech may fill 85% of a post video (57
   words in 25 s), not 60% (40): the prompt aimed at 24 words, and the first real shot lists said two or three words
   a shot, then silence. The prompt now aims at 45. The last shot stays silent, the music mix treats the voice as
   dense, and the spawn intro keeps its own 60%.
   All the shots' prompts add up to at most 2500 characters (fal's prompt limit, `max_prompt_chars`): past it, the
   delivery line goes from the later speaking shots (the first keeps it), then the shared setting from the later shots.
   The first paid try was refused at 2551 before anything was sent.
4. **A frame check, and one paid retry.** Right after a post video is made, and before the music, one frontier call
   looks at its frames (6 of them) for deformed hands, faces and bodies and for merged people. If it sees one, the
   video is made once more (its own media part, so a retried activity never pays twice), checked again, and the one
   with fewer problems is kept; the review card says what was seen and done. Never a third video. A retry the
   budgets refuse, or a check that can't be made, keeps the first video. The owner approved this retry on
   2026-12-23: a video costs about USD 3.93 (25 s of Kling 4.0 at USD 0.157), the check about USD 0.02.
5. **Portraits of who comes back.** The second time someone of the story is in a post, their look is written once
   (one mid call, or the side character's look if it has one), a portrait is made of it in the house style (one
   image, about USD 0.04), and both are kept: the portrait in the story state, the look as the side character's.
   Every later file that names them sends it: a Kling element of its own (`@Element2`, at most 3 people), a reference
   of a photo-style image (`@ImageN`), and for a cartoon still, which sends no reference images (0034: the LoRA's
   edit endpoint has no price), the look in its prompt. Without a portrait, a file is made as before.
6. **A post video is as long as media.toml says.** The fal client made 30 s unless told otherwise, and neither the
   worker nor the cartoon kit told it, while posts are 25 s since 0043: a post video was refused before it was paid.
   The client now takes media.toml's length; the spawn's intro still passes its own.

## Consequences

- A post video can now cost two videos: about USD 7.9 at most, against 3.9. The weekly media budget still caps it.
- The bench uses no real media: none of 4 and 5 runs there. The clips lab (`python -m tests.simulation.clips`) makes
  the shot lists, and the paid test clips, of three big moments of Elias.
- A side character who comes back costs about USD 0.04 once.

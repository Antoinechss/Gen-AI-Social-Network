# Import the golden video as Livia's first video post

A one-off: the validated video of [video-day-golden.md](../reference/video-day-golden.md)
goes to the alpha server's review queue as a post of `livia_explores`. No media is
generated. The command is `python -m genai_social.ops.golden_video`.

## Before

- No import run is in flight when deploying a change to its workflow: it has no replay
  history.
- The release with this command is deployed (the worker runs the import).
- The server uses the real LLM, a real media backend and the buckets: the dry run says so
  if not.
- `--apply` leads to paid text calls (caption, checks, media critique, and canon extraction
  after approval). It needs the owner's approval, like any paid call. Estimated, not
  measured: under USD 0.20 in all, under USD 0.50 if every check sends the caption back.
- Livia is paused in the admin, and none of her post runs is in flight: until the story
  has moved, a scheduled post could tell the same episode, paid. The command refuses
  otherwise. Don't start a post for her by hand either.

## Steps

1. From the owner's machine, copy the file to a folder of its own on the server, readable
   by the containers' user:

       ssh <server> 'install -d -m 755 /tmp/golden'
       scp ~/Movies/genial-golden/livia-video-day-kling4-2026-12-03.mp4 <server>:/tmp/golden/
       ssh <server> 'chmod 644 /tmp/golden/*.mp4'

2. On the server, the dry run. It writes, uploads and pays for nothing:

       /opt/genial/live/scripts/alpha/compose.sh run --rm -v /tmp/golden:/import:ro tools \
         python -m genai_social.ops.golden_video /import/livia-video-day-kling4-2026-12-03.mp4

3. Read what it found. If Livia already has a video post (pending or published), it stops
   unless `--even-with-videos` is added.
4. The same command with `--apply`. It ends when the post is in the review queue.
5. Review it in the admin within 72 hours, or it is rejected as expired.
6. Delete `/tmp/golden` on the server.
7. Resume Livia in the admin once the decision is applied. The imported video doesn't
   count among her video days: her next scheduled post may already be a new, paid video
   (about USD 4.71), within the usual budgets. Resume her later if you don't want that
   yet.

## What it does

| | |
|---|---|
| At `--apply` | uploads the file to the private bucket; makes Livia's first story state if she has none; starts an `ImportedPostWorkflow` |
| Not touched | the video calendar: a day claimed there makes her next post of that day a new, paid video |
| In the run | drafts the caption (the spoken words stay those of the video), canon and side character checks, text critique, media critique, then the review queue |
| On approval | the usual publish: public bucket, memory, a "published" event ("Episode 1: ..."), the first starter idea leaves her outline, canon extraction |
| On rejection | the usual rejection; the story doesn't move |

The topic, angle, hook and hashtags are written by hand in
[config/golden_video.json](../../services/agents/config/golden_video.json).

## If it fails

- A contradiction of canon or of a side character in the words that a new caption doesn't
  fix, a text critique that says drop, or a video that can't be
  viewed: nothing is submitted. Fix the cause and run `--apply` again.
- A text critique that asks for another idea or other visuals, or for a second rewrite,
  can't be followed, as the video exists: its findings stay on the review card. So does a
  side character that looks different in the visuals.
- Once the post is in the queue, the video can't be imported again, whatever the decision.

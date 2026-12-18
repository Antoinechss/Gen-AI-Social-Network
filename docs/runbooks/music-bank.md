# The music bank

Real tracks the owner picked by hand (ADR 0057). Free and local: nothing here pays.

## Folder

One folder per mood, the number only orders them:

```
Music/
  1 party/   2 sunny/   3 funny/   4 romantic/   5 suspense/   6 emotional/   7 action/
```

Only MP3 files. The file name is kept as the source in the database. Keep the folder out of
Git (the repository is public): it lives on the owner's machine and, once imported, in the
private bucket.

## Import

On the machine with the folder, with the database and storage settings of the place you import
to (the alpha: copy the folder to the server first, for example `rsync -a Music/ server:/opt/genial/music/`
and mount it, or run the command from a machine that has the alpha's settings):

```bash
cd services/agents
uv run python -m genai_social.music import ~/Music/genials        # a dry run: what it reads, what it refuses
uv run python -m genai_social.music import ~/Music/genials --apply
```

The dry run prints one line per file (tempo, loudness, true peak, strong sections, starts) and
says why a file is refused: not an MP3 or broken, under 45 s or over 10 minutes, silent, no
steady beat, or the same file as another. Importing again changes nothing (checksums). The exit
code is 1 when a file was refused, so a script can tell.

A file with no steady beat is taken only in `emotional` and `suspense` (`[bank.no_beat]`): its line
says "no steady beat" and how many swells (rises in level after a quieter stretch) a video can
start on. Its mixes get the same QA, which a track that swings a lot between loud and quiet often
fails: listen with `preview` before counting on it.

Each file also gets an **energy** (calm, medium or high) from its tempo and the level of its
strong sections (`[bank.energy]` in `config/music.toml`), and the dry run ends with the split per
mood. If one is wrong, override it by name (the file name, with or without `.mp3`), in the dry
run to check and then with `--apply`; it also works on a file already in the bank:

```bash
uv run python -m genai_social.music import ~/Music/genials-bank --energy "some track.mp3=calm"
```

## Listen to a mix before anything is published (free)

On any video you already have (Elias's intro, a post's file):

```bash
cd services/agents
uv run python -m genai_social.music preview ~/Videos/elias-intro.mp4 --folder ~/Music/genials --mood sunny
uv run python -m genai_social.music preview ~/Videos/elias-intro.mp4 --track "~/Music/genials/2 sunny/some track.mp3" --out ~/Desktop/test.mp4
```

It finds the cuts (by comparing frames) and the speech (on the real audio), puts the track under
the video as the recipe says, writes `<video>-music-preview.mp4` next to the video (or `--out`),
and prints what it did: where in the track the music starts, which cut a strong bar lands on, and
every QA check with its limit. It touches no database, no storage and no paid service. The exit
code is 1 when the QA refuses the mix (the file is still written, to listen to).

All the numbers are in `config/music.toml`: `[bank.mix]` (levels, duck, low-pass, times) and
`[bank.qa]` (the checks). Tune them there, by ear, then preview again.

## In production

`GENAI_MUSIC_ENABLED=true` and `GENAI_MUSIC_SOURCE=bank` (the default). Every video, intro included,
takes a track of the plan's mood and energy from the bank (then the nearest energy, then the
closest mood): none the genial used in its last 5 videos, none anyone used in the last
3, and the closest mood when one is empty. While the bank is empty the generated music (ADR 0046)
is used, so import before the first spawn to never pay for a track again. A mix the QA refuses is
mixed again with the music further under the voice, then with another track; if all fail the video
goes out without music.

## What it does not do

It never copies a track to the public bucket, never prints a setting, never calls a paid
service. A refused file stays where it is.

## Lighter videos (ADR 0057)

Every video is encoded once for phones as the very last step (after the music): H.264, at most
720 px wide, the slow preset, about CRF 24 with a 2.5 Mbps ceiling, AAC 128k, faststart. Kling's
originals are 6 to 9 Mbps (20 to 27 MB for 25 s); the encode gives about 1.4 Mbps. The original
stays in the private bucket; the encoded file (a new name) is the one that is published, with
`Cache-Control: public, max-age=31536000, immutable` (public bucket and the API's own media route).
`GENAI_VIDEO_ENCODE=false` turns it off. An encode that fails, saves less than 10% or looks less
like the original than SSIM 0.95 is not used: the video goes out as it was. All in `[encode]` of
`config/media.toml`.

Videos that already exist (Elias's intro and the posts that are published or waiting for review):

```bash
./compose.sh run --rm tools python -m genai_social.media reencode            # a dry run: sizes before and after
./compose.sh run --rm tools python -m genai_social.media reencode --apply    # replace them, then sync
./compose.sh run --rm tools python -m genai_social.media reencode --apply --limit 1   # try one first
```

Free (ffmpeg, no paid call) and repeatable: a video already encoded is skipped. With `--apply` the
post gets the new file, the public bucket is synced (the old public copy is removed, the original
stays private).

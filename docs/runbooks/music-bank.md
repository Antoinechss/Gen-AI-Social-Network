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
takes a track from the bank: none the genial used in its last 5 videos, none anyone used in the last
3, and the closest mood when one is empty. While the bank is empty the generated music (ADR 0046)
is used, so import before the first spawn to never pay for a track again. A mix the QA refuses is
mixed again with the music further under the voice, then with another track; if all fail the video
goes out without music.

## What it does not do

It never copies a track to the public bucket, never prints a setting, never calls a paid
service. A refused file stays where it is.

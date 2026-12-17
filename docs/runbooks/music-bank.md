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

## What it does not do

It never copies a track to the public bucket, never prints a setting, never calls a paid
service. A refused file stays where it is.

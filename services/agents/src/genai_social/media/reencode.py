"""Encode the videos that already exist for phones (ADR 0057): `python -m genai_social.media
reencode [--apply] [--limit N]`.

Free and repeatable. A dry run (the default) encodes each video to a temporary file, says its
size before and after and how alike it looks (SSIM), and keeps nothing. With `--apply` the
encoded file becomes the post's file (a new name: caches never see a changed file), the original
stays in the private bucket, and the public bucket is brought in line afterwards by `sync`.
A video already encoded is skipped, so running it again does nothing new.
"""

import asyncio
import logging
from collections.abc import Callable
from typing import Protocol
from uuid import uuid4

from sqlalchemy import select, update

from genai_social.db.engine import Sessions
from genai_social.db.platform_tables import PostRow
from genai_social.db.video_encodes import EncodeRecord, PostgresEncodes
from genai_social.media import encode
from genai_social.media.storage import SCHEME, MediaStorage
from genai_social.music.audio import AudioError

logger = logging.getLogger(__name__)


class Syncs(Protocol):
    async def sync(self) -> object: ...


def _mb(n: int) -> str:
    return f"{n / 1e6:.1f} MB"


async def reencode(
    sessions: Sessions,
    storage: MediaStorage,
    public: Syncs,
    *,
    apply: bool,
    limit: int | None = None,
    say: Callable[[str], None] = print,
    settings: encode.EncodeSettings | None = None,
) -> int:
    """0 when every video was encoded or skipped for a good reason, 1 if any failed."""
    settings = settings or encode.load_encode_settings()
    encodes = PostgresEncodes(sessions)
    async with sessions() as session:
        rows = (
            await session.execute(
                select(PostRow.id, PostRow.topic, PostRow.status, PostRow.media_uri)
                .where(
                    PostRow.format == "video",
                    PostRow.status.in_(("published", "pending_review")),
                    PostRow.media_uri.startswith(SCHEME),
                )
                .order_by(PostRow.created_at)
            )
        ).all()
    before = after = changed = failed = skipped = 0
    for post_id, topic, status, uri in rows:
        if limit is not None and changed >= limit:
            break
        label = f"{str(post_id)[:8]} ({status}) {topic[:40]!r}"
        if await encodes.is_encoded(uri):
            say(f"  skip     {label}: already encoded")
            skipped += 1
            continue
        try:
            source = await asyncio.to_thread(storage.path, uri)
            with storage.incoming() as out:
                result = await asyncio.to_thread(encode.encode, source, out, settings)
                if not result.worth_using(settings):
                    say(
                        f"  keep     {label}: {_mb(result.bytes_before)} -> {_mb(result.bytes_after)} "
                        f"is not worth it (SSIM {result.ssim})"
                    )
                    skipped += 1
                    continue
                line = (
                    f"{label}: {_mb(result.bytes_before)} ({result.mbps_before:.1f} Mbps) -> "
                    f"{_mb(result.bytes_after)} ({result.mbps_after:.1f} Mbps), "
                    f"{result.saving:.0%} smaller, SSIM {result.ssim}"
                )
                if not apply:
                    say(f"  would    {line}")
                else:
                    new = await asyncio.to_thread(storage.save, out, f"{uuid4()}.mp4")
                    await encodes.add(
                        EncodeRecord(
                            uri,
                            new,
                            result.bytes_before,
                            result.bytes_after,
                            result.ssim,
                        )
                    )
                    async with sessions.begin() as session:
                        await session.execute(
                            update(PostRow)
                            .where(PostRow.id == post_id, PostRow.media_uri == uri)
                            .values(media_uri=new)
                        )
                    say(f"  encoded  {line}")
        except (AudioError, OSError) as exc:
            say(f"  FAILED   {label}: {exc}")
            failed += 1
            continue
        before += result.bytes_before
        after += result.bytes_after
        changed += 1
    say(
        f"{changed} {'encoded' if apply else 'to encode'}: {_mb(before)} -> {_mb(after)}"
        + (f" ({1 - after / before:.0%} smaller)" if before else "")
        + f"; {skipped} skipped, {failed} failed"
    )
    if not apply:
        say("a dry run: nothing was changed. Add --apply to encode them.")
    elif changed:
        await public.sync()
        say("the public bucket is in line (originals stay in the private bucket)")
    return 1 if failed else 0

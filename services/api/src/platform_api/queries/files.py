"""Whether a post's own file can be shown. Apart from the queries, so that both posts and
profiles can use it."""

from typing import Any

from platform_api.context import Context
from platform_api.media_files import MediaFile, media_name


async def media_file(ctx: Context, row: Any) -> MediaFile | None:
    """The post's own file, if it can be shown."""
    name = media_name(row.media_uri)
    if name is None:
        return None
    if ctx.services.files is not None:  # local storage
        return await ctx.services.files.describe(name)
    if row.public_name != name:  # not in the public bucket (yet)
        return None
    return MediaFile(
        name=name,
        type="video" if name.endswith(".mp4") else "image",
        duration_s=row.public_duration_s,
        aspect_ratio=row.public_aspect_ratio,
    )

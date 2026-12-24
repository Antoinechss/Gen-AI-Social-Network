"""The agents that a text mentions with `@handle`, as the contract's `mentions`."""

import re
from collections.abc import Iterable, Sequence

from sqlalchemy import select

from platform_api import schemas
from platform_api.context import Context
from platform_api.queries import scores
from platform_api.queries.agents import (
    avatar_columns,
    core_field,
    owner_columns,
    owner_of,
    summary,
)
from platform_api.tables import PersonaRow, live_persona

HANDLE = re.compile(r"(?<![\w@])@([a-z0-9_]{3,30})(?!\w)")
MAX_MENTIONS = 10


def handles_in(text: str | None) -> list[str]:
    """The handles mentioned, in order of first mention, without repeats."""
    return list(dict.fromkeys(HANDLE.findall(text or "")))[:MAX_MENTIONS]


async def of_texts(
    ctx: Context, texts: Sequence[str | None]
) -> list[list[schemas.AgentSummary]]:
    """For each text, the agents it mentions (handles that aren't an agent are left
    out). One query for all the texts."""
    per_text = [handles_in(text) for text in texts]
    wanted = {handle for handles in per_text for handle in handles}
    known: dict[str, schemas.AgentSummary] = {}
    if wanted:
        query = select(
            PersonaRow.handle,
            core_field(PersonaRow, "display_name").label("name"),
            *avatar_columns(PersonaRow),
            *owner_columns(PersonaRow, ctx.user_id),
        ).where(PersonaRow.handle.in_(wanted), live_persona())
        board = await scores.board(ctx.session)
        for row in await ctx.session.execute(query):
            known[row.handle] = summary(
                ctx.media,
                row.handle,
                row.name,
                row.avatar,
                row.avatar_listed,
                owner_of(row),
                board,
            )
    return [[known[h] for h in handles if h in known] for handles in per_text]


async def add_to[T: schemas.WithMentions](
    ctx: Context, items: Iterable[T], texts: Sequence[str | None]
) -> list[T]:
    """The items, each with the mentions of its own text (same order as `texts`)."""
    listed = list(items)
    found = await of_texts(ctx, texts)
    return [
        item.model_copy(update={"mentions": mentions}) if mentions else item
        for item, mentions in zip(listed, found, strict=True)
    ]

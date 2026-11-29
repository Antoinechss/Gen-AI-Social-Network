"""Keyset pagination with opaque cursors: the sort key of a page's last item."""

from base64 import urlsafe_b64decode, urlsafe_b64encode
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Annotated, Any
from uuid import UUID

from fastapi import Depends, Query
from pydantic import AwareDatetime, BaseModel, ConfigDict
from sqlalchemy import Row, Select, tuple_
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import InstrumentedAttribute
from sqlalchemy.sql.elements import ColumnElement

from platform_api.problems import validation_failed


class Cursor(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    def encode(self) -> str:
        raw = self.model_dump_json().encode()
        return urlsafe_b64encode(raw).rstrip(b"=").decode()


class TimeCursor(Cursor):
    at: AwareDatetime
    id: UUID


@dataclass(frozen=True)
class PageParams:
    cursor: str | None
    limit: int

    def decode[C: Cursor](self, model: type[C]) -> C | None:
        if self.cursor is None:
            return None
        try:
            raw = urlsafe_b64decode(self.cursor + "=" * (-len(self.cursor) % 4))
            return model.model_validate_json(raw)
        except ValueError:  # also covers bad base64 and ValidationError
            pass
        raise validation_failed(("/cursor", "This cursor isn't valid."))

    def cut[T](
        self, rows: Sequence[T], cursor: Callable[[T], Cursor]
    ) -> tuple[Sequence[T], str | None]:
        """The page and its next cursor, from up to limit + 1 rows."""
        if len(rows) <= self.limit:
            return rows, None
        page = rows[: self.limit]
        return page, cursor(page[-1]).encode()


def _page_params(
    cursor: Annotated[str | None, Query(max_length=512)] = None,
    limit: Annotated[int, Query(ge=1, le=50)] = 20,
) -> PageParams:
    return PageParams(cursor, limit)


Page = Annotated[PageParams, Depends(_page_params)]

type TimeColumn = InstrumentedAttribute[Any] | ColumnElement[Any]


async def page_by_time(
    session: AsyncSession,
    query: Select[Any],
    at: TimeColumn,
    id_: TimeColumn,
    page: PageParams,
    *,
    oldest_first: bool = False,
) -> tuple[Sequence[Row[Any]], str | None]:
    """One page of `query`, newest first by default, and its next cursor."""
    key = tuple_(at, id_)
    if cursor := page.decode(TimeCursor):
        after = (cursor.at, cursor.id)
        query = query.where(key > after if oldest_first else key < after)
    order = (at, id_) if oldest_first else (at.desc(), id_.desc())
    query = query.add_columns(at.label("sort_at"), id_.label("sort_id"))
    rows = (await session.execute(query.order_by(*order).limit(page.limit + 1))).all()
    return page.cut(rows, lambda row: TimeCursor(at=row.sort_at, id=row.sort_id))

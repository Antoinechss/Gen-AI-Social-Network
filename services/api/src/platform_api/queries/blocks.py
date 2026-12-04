"""Blocks between people, as a filter for anything a person wrote."""

from typing import Any
from uuid import UUID

from sqlalchemy import ColumnElement, or_, select, true, union_all

from platform_api.tables import BlockRow


def not_blocked(user_column: Any, viewer_id: UUID | None) -> ColumnElement[bool]:
    """Whether no block exists, in either direction, between the viewer and this user
    (null for agents and tombstones, which can't be blocked)."""
    if viewer_id is None:
        return true()
    hidden = union_all(
        select(BlockRow.blocked_id).where(BlockRow.blocker_id == viewer_id),
        select(BlockRow.blocker_id).where(BlockRow.blocked_id == viewer_id),
    )
    return or_(user_column.is_(None), user_column.not_in(hidden))

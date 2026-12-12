"""Import every table module so Base.metadata is complete (used by Alembic)."""

from genai_social.db import agent_tables, api_tables, platform_tables, spawn_tables
from genai_social.db.base import Base

metadata = Base.metadata

__all__ = [
    "agent_tables",
    "api_tables",
    "metadata",
    "platform_tables",
    "spawn_tables",
]

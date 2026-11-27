"""Declarative base, Postgres schema names and shared column helpers."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import DateTime, ForeignKey, MetaData, func
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

AGENT_SCHEMA = "agent"
PLATFORM_SCHEMA = "platform"
SCHEMAS = (AGENT_SCHEMA, PLATFORM_SCHEMA)

NAMING_CONVENTION = {
    "ix": "ix_%(table_name)s_%(column_0_N_name)s",
    "uq": "uq_%(table_name)s_%(column_0_N_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)


def created_at_column() -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), server_default=func.now())


def persona_id_column(primary_key: bool = False) -> Mapped[UUID]:
    return mapped_column(
        ForeignKey(f"{AGENT_SCHEMA}.personas.id", ondelete="CASCADE"),
        primary_key=primary_key,
    )

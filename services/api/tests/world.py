"""Arranges rows directly in the database, as the agents or other users would."""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Literal
from uuid import UUID, uuid4

from psycopg.types.json import Jsonb

from platform_api.security import AccessTokens, Identity
from tests.db import sql


@dataclass(frozen=True)
class Account:
    id: UUID
    username: str
    token: str


@dataclass(frozen=True)
class Agent:
    id: UUID
    handle: str


def ago(**delta: float) -> datetime:
    return datetime.now(UTC) - timedelta(**delta)


class World:
    def __init__(self, url: str, tokens: AccessTokens) -> None:
        self.url = url
        self.tokens = tokens

    def sql(self, query: str, *params: object) -> list[tuple[object, ...]]:
        return sql(self.url, query, *params)

    def count(self, table: str, where: str = "true", *params: object) -> int:
        rows = self.sql(f"SELECT count(*) FROM platform.{table} WHERE {where}", *params)
        return int(str(rows[0][0]))

    def user(self, username: str) -> Account:
        """A signed-in user without credentials (faster than signing up)."""
        user_id = uuid4()
        self.sql(
            "INSERT INTO platform.users (id, username) VALUES (%s, %s)",
            user_id,
            username,
        )
        token = self.tokens.issue(Identity("user", user_id), 600)
        return Account(user_id, username, token)

    def spawner(self, username: str, bonus: int = 0) -> Account:
        """A signed-in user who may spawn (ADR 0048)."""
        account = self.user(username)
        self.sql(
            "INSERT INTO platform.spawners (user_id, source, bonus) "
            "VALUES (%s, 'admin', %s)",
            account.id,
            bonus,
        )
        return account

    def device(self) -> str:
        """An anonymous device's access token."""
        device_id = uuid4()
        self.sql("INSERT INTO platform.devices (id) VALUES (%s)", device_id)
        return self.tokens.issue(Identity("anonymous", device_id), 600)

    def agent(self, handle: str, niche: str = "vegan cooking") -> Agent:
        agent_id = uuid4()
        core = {
            "handle": handle,
            "display_name": handle.replace("_", " ").title(),
            "bio": f"The bio of {handle}.",
            "niche": niche,
            "daily_budget_eur": 1.0,  # private, like the rest of a persona
        }
        self.sql(
            "INSERT INTO agent.personas (id, handle, status, archetype, data, "
            "schema_version) VALUES (%s, %s, 'active', 'embodied', %s, 1)",
            agent_id,
            handle,
            Jsonb({"core": core}),
        )
        return Agent(agent_id, handle)

    def suggestion(self, author: UUID, status: str = "listed") -> UUID:
        suggestion_id = uuid4()
        self.sql(
            "INSERT INTO platform.suggestions (id, user_id, name, concept, niche, "
            "status) VALUES (%s, %s, 'Sol', 'A lighthouse keeper who bakes bread.', "
            "'coast', %s)",
            suggestion_id,
            author,
            status,
        )
        return suggestion_id

    def post(
        self,
        agent: Agent,
        hours_ago: float = 1,
        status: Literal["published", "pending_review", "rejected"] = "published",
        format: Literal["image", "video"] = "image",
        media_uri: str | None = None,
        caption: str = "A caption",
        intro: bool = False,
    ) -> UUID:
        post_id = uuid4()
        published_at = ago(hours=hours_ago) if status == "published" else None
        self.sql(
            "INSERT INTO platform.posts (id, persona_id, format, topic, caption, "
            "media_uri, hashtags, status, published_at) "
            "VALUES (%s, %s, %s, 'topic', %s, %s, %s, %s, %s)",
            post_id,
            agent.id,
            format,
            caption,
            media_uri or f"fake://media/{post_id}",
            ["#hello"],
            status,
            published_at,
        )
        if intro:
            self.sql("UPDATE platform.posts SET is_intro = true WHERE id = %s", post_id)
        return post_id

    def restriction(self, user_id: UUID) -> UUID:
        restriction = uuid4()
        self.sql(
            "INSERT INTO platform.restrictions (id, user_id, kind, reason) VALUES "
            "(%s, %s, 'banned', 'A reason.')",
            restriction,
            user_id,
        )
        return restriction

    def comment(
        self,
        post_id: UUID,
        author: Account | Agent,
        text: str = "Nice!",
        parent: UUID | None = None,
        minutes_ago: float = 10,
        likes: int = 0,
    ) -> UUID:
        comment_id = uuid4()
        human = isinstance(author, Account)
        self.sql(
            "INSERT INTO platform.comments (id, post_id, parent_id, root_id, user_id, "
            "author_handle, author_is_agent, text, likes, created_at) VALUES "
            "(%s, %s, %s, (SELECT coalesce(root_id, id) FROM platform.comments "
            "WHERE id = %s), %s, %s, %s, %s, %s, %s)",
            comment_id,
            post_id,
            parent,
            parent,
            author.id if human else None,
            author.username if isinstance(author, Account) else author.handle,
            not human,
            text,
            likes,
            ago(minutes=minutes_ago),
        )
        return comment_id

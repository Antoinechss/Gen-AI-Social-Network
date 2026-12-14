"""Exporting genials to a folder before they are purged (ADR 0047).

    personas export HANDLE... --to DIR [--apply]

Everything a genial is, in files a person can read, with a manifest of counts and
checksums (`SHA256SUMS` for `shasum -a 256 -c`). The database rows of every table that
has the genial's id (as JSON lines, without vectors and without anything that says who a
person is), its posts with their captions, comments and media, its own comments, its
files from the assets folder and its costs. What is not exported: emails, user ids,
tokens, secrets.

`personas purge` only deletes what an export holds, and only while the export verifies.
"""

import csv
import hashlib
import json
import shutil
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import UUID

from sqlalchemy import text

from genai_social.agents.schemas.shared import ASSETS_ROOT
from genai_social.db.engine import Sessions
from genai_social.media.storage import MediaStorage, NotOurMedia
from genai_social.personas import inventory
from genai_social.personas.inventory import Inventory, MediaRef, Table

MANIFEST = "manifest.json"
SUMS = "SHA256SUMS"
README = "README.txt"
FORMAT = 1
CHUNK = 1024 * 1024

README_TEXT = """Archive of genials that were removed from the alpha (ADR 0047).

Made by `personas export`. Private: it holds the comments of the alpha's testers (their
usernames and what they wrote, no emails and no ids). Keep it in a private folder.

  manifest.json   what each genial held (counts) and the checksum of every file
  SHA256SUMS      check it with: shasum -a 256 -c SHA256SUMS
  <handle>/       persona.json, story.md, db/ (every table, one JSON line per row),
                  posts/ (one folder per post: post.json, comments.json, its media),
                  posts.csv, comments_by_genial.csv, costs.csv, media_jobs/ (media that
                  never became a post), avatar/, assets/ (reference images, voice clip),
                  schedules.json
"""


class ExportError(RuntimeError):
    pass


def _json(data: object) -> str:
    return json.dumps(data, indent=2, ensure_ascii=False, default=str) + "\n"


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as file:
        while chunk := file.read(CHUNK):
            digest.update(chunk)
    return digest.hexdigest()


@dataclass
class Plan:
    """What an export would do, from reads only."""

    inventories: list[Inventory]
    sizes: dict[str, dict[str, int | None]] = field(default_factory=dict)
    """{handle: {media name: bytes or None when the file is missing}}"""

    def bytes(self, handle: str) -> int:
        return sum(s or 0 for s in self.sizes.get(handle, {}).values())

    def missing(self, handle: str) -> list[str]:
        return sorted(n for n, s in self.sizes.get(handle, {}).items() if s is None)


def plan(inventories: list[Inventory], storage: MediaStorage) -> Plan:
    result = Plan(inventories)
    for inv in inventories:
        result.sizes[inv.handle] = {
            name: inventory.media_size(storage, name) for name in inv.media_names
        }
    return result


def describe(found: Plan, out: Callable[[str], None]) -> None:
    for inv in found.inventories:
        state = "archived" if inv.archived else "not archived"
        out(f"@{inv.handle} ({state})")
        out(
            f"  posts {inv.posts} ({inv.published} published); comments on them "
            f"{inv.comments_on_posts}; its own comments {inv.comments_by_genial}"
        )
        out(
            f"  media files {len(inv.media_names)} "
            f"({found.bytes(inv.handle) / 1e6:.1f} MB), assets {len(inv.assets)} file(s)"
        )
        if missing := found.missing(inv.handle):
            out(f"  not in the bucket (listed in the manifest): {len(missing)}")
        rows = {name: n for name, n in inv.tables.items() if n}
        out(
            "  rows: "
            + (", ".join(f"{k} {v}" for k, v in sorted(rows.items())) or "none")
        )
        if inv.owned:
            out("  WARNING: a person's genial (spawned): it can't be purged")


async def export(
    sessions: Sessions,
    storage: MediaStorage,
    assets_dir: Path,
    handles: Iterable[str],
    dest: Path,
    *,
    schedules: Mapping[str, Any] | None = None,
    out: Callable[[str], None] = print,
) -> dict[str, Any]:
    """Write the export and return its manifest. Raises ExportError."""
    if (dest / MANIFEST).exists():
        raise ExportError(f"{dest} already holds an export: choose another folder")
    dest.mkdir(parents=True, exist_ok=True)
    found = await inventory.gather(sessions, handles, assets_dir=assets_dir)
    if any(inv.owned for inv in found):
        raise ExportError("a person's genial can't be exported for a purge")
    all_tables = await inventory.tables(sessions)
    source_sums: dict[str, str] = {}
    genials: dict[str, Any] = {}
    for inv in found:
        out(f"exporting @{inv.handle} ...")
        folder = dest / inv.handle
        folder.mkdir(exist_ok=True)
        missing = await _write_genial(
            sessions,
            storage,
            assets_dir,
            inv,
            all_tables,
            folder,
            source_sums,
            (schedules or {}).get(inv.handle),
        )
        genials[inv.handle] = {
            "persona_id": str(inv.persona_id),
            "archived": inv.archived,
            "essential": inv.essential(),
            "tables": inv.tables,
            "published_posts": inv.published,
            "assets": list(inv.assets),
            "media": {
                ref.name: {"role": ref.role, "post_id": str(ref.post_id or "")}
                for ref in inv.media
            },
            "media_not_in_bucket": missing,
        }
    (dest / README).write_text(README_TEXT)
    files = _checksums(dest, source_sums)
    async with sessions() as session:
        head = await session.scalar(text("SELECT version_num FROM alembic_version"))
    manifest = {
        "format": FORMAT,
        "created_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "database_revision": head,
        "genials": genials,
        "files": files,
    }
    (dest / MANIFEST).write_text(_json(manifest))
    sums = {**files, MANIFEST: {"sha256": sha256_of(dest / MANIFEST)}}
    lines = "".join(f"{v['sha256']}  {k}\n" for k, v in sorted(sums.items()))
    (dest / SUMS).write_text(lines)
    return manifest


async def _write_genial(
    sessions: Sessions,
    storage: MediaStorage,
    assets_dir: Path,
    inv: Inventory,
    all_tables: tuple[Table, ...],
    folder: Path,
    source_sums: dict[str, str],
    schedule: Any,
) -> list[str]:
    ident = {"id": inv.persona_id}
    async with sessions() as session:
        persona = await _row(session, "agent.personas", all_tables, ident)
        (folder / "persona.json").write_text(_json(persona))
        (folder / "story.md").write_text(await _story(session, inv, persona))
        (folder / "db").mkdir(exist_ok=True)
        for table in all_tables:
            rows = await _rows(session, table, ident)
            if rows:
                lines = "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows)
                (folder / "db" / f"{table.name}.jsonl").write_text(lines)
        await _posts(session, inv, folder)
        await _comments_by(session, inv, folder)
        await _costs(session, inv, folder)
    (folder / "schedules.json").write_text(_json(schedule or {"exported": False}))
    missing = _media(storage, inv, folder, source_sums)
    _assets(assets_dir, inv, folder)
    return missing


async def _rows(session: Any, table: Table, ident: dict[str, Any]) -> list[Any]:
    columns = ", ".join(table.columns)
    query = text(
        f"SELECT to_jsonb(t)::text FROM (SELECT {columns} FROM {table.name} "
        f"WHERE {table.where()}) t ORDER BY 1"
    )
    return [json.loads(raw) for (raw,) in await session.execute(query, ident)]


async def _row(
    session: Any, name: str, all_tables: tuple[Table, ...], ident: dict[str, Any]
) -> Any:
    table = next(t for t in all_tables if t.name == name)
    rows = await _rows(session, table, ident)
    return rows[0] if rows else {}


async def _story(session: Any, inv: Inventory, persona: Mapping[str, Any]) -> str:
    core = (persona.get("data") or {}).get("core", {})
    lines = [f"# @{inv.handle}: {core.get('display_name', '')}", ""]
    for key in ("bio", "niche"):
        if core.get(key):
            lines += [f"**{key}:** {core[key]}", ""]
    ident = {"id": inv.persona_id}
    state = await session.scalar(
        text(
            "SELECT state::text FROM agent.story_states WHERE persona_id = :id "
            "ORDER BY version DESC LIMIT 1"
        ),
        ident,
    )
    if state:
        lines += ["## Story state (latest version)", "", "```json", state, "```", ""]
    facts = (
        await session.execute(
            text(
                "SELECT kind, text FROM agent.canon_facts "
                "WHERE persona_id = :id ORDER BY created_at, id"
            ),
            ident,
        )
    ).all()
    if facts:
        lines += (
            ["## Canon", ""] + [f"- ({kind}) {fact}" for kind, fact in facts] + [""]
        )
    sections = {
        "Chapters (weekly)": (
            "SELECT week_start, text FROM agent.chapter_summaries "
            "WHERE persona_id = :id ORDER BY 1"
        ),
        "Days": (
            "SELECT day, text FROM agent.day_summaries WHERE persona_id = :id ORDER BY 1"
        ),
    }
    for title, query in sections.items():
        rows = (await session.execute(text(query), ident)).all()
        if rows:
            lines += [f"## {title}", ""]
            lines += [f"**{when}** {body}" for when, body in rows] + [""]
    return "\n".join(lines)


async def _posts(session: Any, inv: Inventory, folder: Path) -> None:
    ident = {"id": inv.persona_id}
    rows = (
        await session.execute(
            text(
                "SELECT to_jsonb(p)::text, "
                "(SELECT to_jsonb(m)::text FROM platform.post_metrics m "
                " WHERE m.post_id = p.id ORDER BY captured_at DESC LIMIT 1), "
                "(SELECT count(*) FROM platform.reactions r "
                " WHERE r.post_id = p.id AND r.type = 'like'), "
                "(SELECT count(*) FROM platform.reactions r "
                " WHERE r.post_id = p.id AND r.type = 'dislike'), "
                "(SELECT count(*) FROM platform.saves s WHERE s.post_id = p.id) "
                "FROM platform.posts p WHERE p.persona_id = :id ORDER BY p.created_at, p.id"
            ),
            ident,
        )
    ).all()
    index = []
    for raw, metrics, likes, dislikes, saves in rows:
        post = json.loads(raw)
        folder_name = (
            f"{str(post['created_at'])[:10]}_{post['id'][:8]}_{post['status']}"
        )
        post_folder = folder / "posts" / folder_name
        post_folder.mkdir(parents=True, exist_ok=True)
        comments = await _comments(session, UUID(post["id"]))
        engagement = {
            "latest_metrics": json.loads(metrics) if metrics else None,
            "likes": likes,
            "dislikes": dislikes,
            "saves": saves,
            "comments": len([c for c in comments if not c["deleted_at"]]),
        }
        (post_folder / "post.json").write_text(
            _json({"post": post, "engagement": engagement})
        )
        (post_folder / "comments.json").write_text(_json(comments))
        index.append(
            {
                "folder": f"posts/{folder_name}",
                "id": post["id"],
                "created_at": post["created_at"],
                "status": post["status"],
                "format": post["format"],
                "topic": post["topic"],
                "caption": post["caption"],
                "comments": engagement["comments"],
                "likes": likes,
            }
        )
    _csv(folder / "posts.csv", index)


async def _comments(session: Any, post_id: UUID) -> list[dict[str, Any]]:
    rows = await session.execute(
        text(
            "SELECT id, parent_id, root_id, author_handle, author_is_agent, text, likes, "
            "created_at, deleted_at, hidden_at, removed_at FROM platform.comments "
            "WHERE post_id = :post ORDER BY created_at, id"
        ),
        {"post": post_id},
    )
    return [dict(row._mapping) for row in rows]


async def _comments_by(session: Any, inv: Inventory, folder: Path) -> None:
    rows = await session.execute(
        text(
            "SELECT c.id, c.post_id, c.parent_id, a.handle AS on_post_of, c.text, "
            "c.likes, c.created_at FROM platform.comments c "
            "JOIN platform.posts p ON p.id = c.post_id "
            "JOIN agent.personas a ON a.id = p.persona_id "
            "WHERE c.author_is_agent AND c.author_handle = :handle "
            "ORDER BY c.created_at, c.id"
        ),
        {"handle": inv.handle},
    )
    _csv(folder / "comments_by_genial.csv", [dict(r._mapping) for r in rows])


async def _costs(session: Any, inv: Inventory, folder: Path) -> None:
    rows = await session.execute(
        text(
            "SELECT date_trunc('day', ts)::date AS day, category, provider, model, step, "
            "count(*) AS calls, sum(cost_usd) AS usd FROM agent.cost_events "
            "WHERE persona_id = :id AND NOT demo GROUP BY 1, 2, 3, 4, 5 ORDER BY 1, 2, 3, 4, 5"
        ),
        {"id": inv.persona_id},
    )
    _csv(folder / "costs.csv", [dict(r._mapping) for r in rows])


def _csv(path: Path, rows: list[dict[str, Any]]) -> None:
    with path.open("w", newline="", encoding="utf-8") as file:
        if not rows:
            file.write("")
            return
        writer = csv.DictWriter(file, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def _media(
    storage: MediaStorage,
    inv: Inventory,
    folder: Path,
    source_sums: dict[str, str],
) -> list[str]:
    """Copy each file, remembering its checksum from the bucket so that the final pass can
    tell a bad copy. Returns the names that were not in the bucket."""
    post_folders = {
        path.name.split("_")[1]: path
        for path in (folder / "posts").glob("*")
        if path.is_dir()
    }
    missing = []
    for ref in inv.media:
        target = _target(folder, ref, post_folders)
        target.parent.mkdir(parents=True, exist_ok=True)
        try:
            source = storage.path(f"media://{ref.name}")
        except NotOurMedia:
            missing.append(ref.name)
            continue
        source_sums[str(target.relative_to(folder.parent))] = sha256_of(source)
        shutil.copyfile(source, target)
    return missing


def _target(folder: Path, ref: MediaRef, post_folders: dict[str, Path]) -> Path:
    if ref.role in ("post", "slide") and ref.post_id is not None:
        post_folder = post_folders.get(str(ref.post_id)[:8])
        if post_folder is not None:
            return post_folder / ref.name
    if ref.role == "avatar":
        return folder / "avatar" / ref.name
    return folder / "media_jobs" / ref.name


def _assets(assets_dir: Path, inv: Inventory, folder: Path) -> None:
    source = assets_dir / ASSETS_ROOT / inv.handle
    for name in inv.assets:
        target = folder / "assets" / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source / name, target)


def _checksums(dest: Path, source_sums: Mapping[str, str]) -> dict[str, dict[str, Any]]:
    """Every file written, with its checksum read back from the folder. A media file whose
    copy differs from what was read from the bucket fails the export."""
    files: dict[str, dict[str, Any]] = {}
    for path in sorted(dest.rglob("*")):
        if not path.is_file() or path.name in (MANIFEST, SUMS):
            continue
        relative = str(path.relative_to(dest))
        digest = sha256_of(path)
        if relative in source_sums and source_sums[relative] != digest:
            raise ExportError(f"the copy of {relative} differs from the bucket's file")
        files[relative] = {"sha256": digest, "size": path.stat().st_size}
    return files


def verify(folder: Path) -> dict[str, Any]:
    """Check an export folder against its SHA256SUMS and manifest; return the manifest.
    Raises ExportError naming what is missing, changed or unlisted."""
    manifest_path, sums_path = folder / MANIFEST, folder / SUMS
    if not manifest_path.is_file() or not sums_path.is_file():
        raise ExportError(f"{folder} is not a finished export (no {MANIFEST}/{SUMS})")
    problems = []
    listed = set()
    for line in sums_path.read_text().splitlines():
        digest, _, relative = line.partition("  ")
        listed.add(relative)
        path = folder / relative
        if not path.is_file():
            problems.append(f"missing: {relative}")
        elif sha256_of(path) != digest:
            problems.append(f"changed: {relative}")
    present = {
        str(p.relative_to(folder))
        for p in folder.rglob("*")
        if p.is_file() and p.name != SUMS
    }
    problems += [f"not in {SUMS}: {name}" for name in sorted(present - listed)]
    if problems:
        raise ExportError("the export doesn't verify:\n  " + "\n  ".join(problems[:20]))
    manifest: dict[str, Any] = json.loads(manifest_path.read_text())
    if manifest.get("format") != FORMAT:
        raise ExportError("the export has another format")
    return manifest

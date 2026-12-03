"""The local embedder: the Embedder port on a small CPU model (no download in tests)."""

import asyncio
from pathlib import Path
from uuid import uuid4

import pytest

from genai_social.agents.reasoning.ports import EMBEDDING_DIMENSIONS
from genai_social.llm.local_embedder import LocalEmbedder


class StubModel:
    def __init__(self, size: int = EMBEDDING_DIMENSIONS) -> None:
        self.size = size
        self.seen: list[list[str]] = []

    def embed(self, texts: list[str]):  # type: ignore[no-untyped-def]
        self.seen.append(texts)
        return ([float(len(t))] * self.size for t in texts)


def test_it_embeds_in_order_loads_once_and_is_free() -> None:
    model, loads = StubModel(), []

    def make() -> StubModel:
        loads.append(1)
        return model

    embedder = LocalEmbedder(model=make)
    pid = uuid4()

    async def main() -> None:
        assert await embedder.embed([], persona_id=pid) == []
        assert not loads  # nothing to embed: the model isn't even loaded
        first = await embedder.embed(["ab", "abcd"], persona_id=pid)
        await embedder.embed(["x"], persona_id=pid)
        assert [v[0] for v in first] == [2.0, 4.0]
        assert all(len(v) == EMBEDDING_DIMENSIONS == 384 for v in first)

    asyncio.run(main())
    assert len(loads) == 1 and model.seen == [["ab", "abcd"], ["x"]]


def test_a_model_of_the_wrong_size_is_refused() -> None:
    embedder = LocalEmbedder(model=lambda: StubModel(size=1536))
    with pytest.raises(RuntimeError, match="1536 dimensions, expected 384"):
        asyncio.run(embedder.embed(["hi"], persona_id=uuid4()))


# --- The pinned model ---


def make_snapshot(cache: "Path", content: dict[str, bytes]) -> "Path":
    from genai_social.llm import local_embedder as le

    folder = cache / f"models--{le.REPO.replace('/', '--')}" / "snapshots" / le.REVISION
    folder.mkdir(parents=True)
    for name, data in content.items():
        (folder / name).write_bytes(data)
    return folder


def test_the_pinned_model_is_used_from_the_cache_and_checked(
    tmp_path: "Path", monkeypatch: pytest.MonkeyPatch
) -> None:
    import hashlib

    from genai_social.llm import local_embedder as le

    content = {name: name.encode() for name in le.FILES}
    monkeypatch.setattr(
        le, "FILES", {n: hashlib.sha256(b).hexdigest() for n, b in content.items()}
    )

    def no_network(**_: object) -> str:
        raise AssertionError("the cache has it: nothing is downloaded")

    monkeypatch.setattr("huggingface_hub.snapshot_download", no_network)
    folder = make_snapshot(tmp_path, content)
    assert le.ensure_model(tmp_path) == folder

    (folder / "model_optimized.onnx").write_bytes(b"other weights")
    with pytest.raises(le.ModelChanged, match="model_optimized.onnx"):
        le.ensure_model(tmp_path)


def test_a_download_asks_for_the_pinned_revision_and_is_checked(
    tmp_path: "Path", monkeypatch: pytest.MonkeyPatch
) -> None:
    import hashlib

    from genai_social.llm import local_embedder as le

    content = {name: name.encode() for name in le.FILES}
    monkeypatch.setattr(
        le, "FILES", {n: hashlib.sha256(b).hexdigest() for n, b in content.items()}
    )
    asked: dict[str, object] = {}

    def fake_download(**kwargs: object) -> str:
        asked.update(kwargs)
        return str(make_snapshot(tmp_path / "dl", content))

    monkeypatch.setattr("huggingface_hub.snapshot_download", fake_download)
    le.ensure_model(tmp_path)  # empty cache: it downloads
    assert asked["revision"] == le.REVISION and asked["repo_id"] == le.REPO
    assert set(asked["allow_patterns"]) == set(content)  # type: ignore[call-overload]

    def tampered(**_: object) -> str:
        return str(make_snapshot(tmp_path / "bad", {**content, "tokenizer.json": b"x"}))

    monkeypatch.setattr("huggingface_hub.snapshot_download", tampered)
    with pytest.raises(le.ModelChanged, match="tokenizer.json"):
        le.ensure_model(tmp_path / "empty")

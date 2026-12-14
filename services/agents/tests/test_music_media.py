"""The music model as a paid media job (ADR 0046): saved before it's sent, never paid twice, our own
mp3, and in the ledger as a `video` call under the step `Music`."""

import asyncio
from decimal import Decimal
from pathlib import Path

import pytest
from temporalio.testing import ActivityEnvironment

from genai_social.agents.reasoning.context import StepFailed
from genai_social.media.config import load_media_config
from genai_social.media.storage import extension_of, media_name
from tests.factories import embodied_module, make_persona
from tests.media_fakes import MediaLab, answer, fal_provider

MP3 = b"ID3\x04\x00\x00\x00\x00\x00\x00" + b"audio"
TRACK = answer(200, {"audio": {"url": "https://v3b.fal.media/track.mp3"}})


def make(media: MediaLab, key: str = "t") -> str:
    """One attempt of the same activity: its run and activity ids never change."""

    async def music() -> str:
        return await media.client.music(
            "Instrumental, chill afro-house.",
            persona=media.persona,
            step="Music",
            key=key,
        )

    return asyncio.run(ActivityEnvironment().run(music))


def lab(tmp_path: Path, file: bytes = MP3) -> MediaLab:
    persona = make_persona(embodied_module())
    return MediaLab(tmp_path, persona, fal_provider(result=[TRACK], files=[file]))


def test_a_track_is_made_by_the_music_model_and_kept_as_our_own_mp3(
    tmp_path: Path,
) -> None:
    media = lab(tmp_path)
    uri = make(media)
    assert media_name(uri) and uri.endswith(".mp3")  # ours, never the provider's URL
    assert extension_of(media.storage.path(uri)) == "mp3"
    [sent] = media.provider.submits
    model = load_media_config("fal").provider.music
    assert model == "fal-ai/minimax-music/v2.6" and sent.url.endswith(model)
    body = sent.body or {}
    assert body["is_instrumental"] is True and body["prompt"].startswith("Instrumental")
    assert (
        "lyrics" not in body and "duration" not in body
    )  # the model has no duration control


def test_a_track_costs_015_dollars_under_the_step_music(tmp_path: Path) -> None:
    media = lab(tmp_path)
    make(media)
    [reservation] = media.ledger.reservations.values()
    assert (reservation.category, reservation.step) == ("video", "Music")
    assert media.ledger.total == Decimal("0.15")


def test_the_same_work_never_pays_for_a_track_twice(tmp_path: Path) -> None:
    media = lab(tmp_path)
    first = make(media)
    again = make(media)
    assert again == first and len(media.provider.submits) == 1


def test_something_that_is_not_an_mp3_is_never_kept(tmp_path: Path) -> None:
    media = lab(tmp_path, b"\x00\x00\x00\x18ftypmp42video")  # a video, not a track
    with pytest.raises(StepFailed, match="mp3"):
        make(media)

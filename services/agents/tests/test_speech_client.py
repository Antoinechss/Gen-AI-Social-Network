"""Text to speech through the paid client, and what code adds to a provider's file: the
persona's overlay and, for personas the provider can't narrate, its voice-over."""

import asyncio
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from temporalio.testing import ActivityEnvironment

from genai_social.agents.reasoning.context import StepFailed
from genai_social.agents.schemas.archetypes import FICTIONAL_CHARACTER, FICTIONAL_PERSON
from genai_social.agents.schemas.loop import GenerationSpec
from genai_social.agents.schemas.overlay import OverlayText
from genai_social.agents.schemas.persona import Persona
from genai_social.llm.prices import UnknownPrice
from genai_social.media import ffmpeg
from genai_social.media.speech import SpokenAudio
from tests.factories import (
    HANDLE,
    VOICE,
    embodied_module,
    faceless_module,
    make_persona,
    partial_module,
)
from tests.media_fakes import MP4, TTS_PRICE, MediaLab, answer, fal_provider
from tests.render_helpers import (
    differs,
    duration,
    frame,
    make_png,
    make_video,
    make_wav,
    needs_ffmpeg,
    streams,
)
from tests.test_media_client import attempt, image, video

F5 = "fal-ai/f5-tts"
HEYGEN = "heygen/heygen-voice/turbo"
CLIP = f"assets/personas/{HANDLE}/voice.mp3"
VOICE_WITH_CLIP = VOICE | {"clip": CLIP}


def hands(**voice: Any) -> Persona:
    return make_persona(
        partial_module(voice=VOICE_WITH_CLIP | voice), content_mode="creative"
    )


def faceless(**module: Any) -> Persona:
    return make_persona(faceless_module(voice=VOICE_WITH_CLIP, **module))


def wav_answer(field: str = "audio_url") -> Any:
    return answer(200, {field: {"url": "https://v3.fal.media/speech.wav"}})


def speaking(
    tmp_path: Path, persona: Persona, model: str = F5, *, video: bool = False
) -> MediaLab:
    """A lab whose provider answers, in order: a video (if `video`), then speech."""
    wav = make_wav(tmp_path / "speech-source.wav", 2.0).read_bytes()
    replies = [wav_answer("audio" if model == HEYGEN else "audio_url")]
    if video:
        replies.insert(0, answer(200, {"video": {"url": "https://v3.fal.media/o.mp4"}}))
    lab = MediaLab(
        tmp_path, persona, fal_provider(result=replies, files=[wav]), tts=model
    )
    lab.add_asset(CLIP, b"ID3 a recording of the voice")
    return lab


async def say(lab: MediaLab, text: str) -> tuple[float, bool]:
    async with lab.client.speak(text, persona=lab.persona, step="Narrate") as audio:
        assert isinstance(audio, SpokenAudio)
        return audio.duration_s, audio.path.is_file()


# --- Speech jobs ---


@needs_ffmpeg
def test_a_text_is_spoken_in_the_personas_own_voice_and_paid_by_its_length(
    tmp_path: Path,
) -> None:
    lab = speaking(tmp_path, hands())
    seconds, existed = asyncio.run(ActivityEnvironment().run(say, lab, "Hello there"))
    assert (seconds, existed) == (pytest.approx(2.0, abs=0.1), True)

    [sent] = lab.provider.submits
    assert sent.url == f"https://queue.fal.run/{F5}"
    assert sent.body is not None
    assert sent.body["gen_text"] == "Hello there"
    assert sent.body["ref_audio_url"].startswith("data:audio/mpeg;base64,")
    assert sent.body["enable_safety_checker"] is True
    [(call_id, reservation)] = lab.ledger.reservations.items()
    assert reservation.category == "video"  # counted with the other media
    cost = lab.ledger.settlements[call_id].cost_usd
    assert cost == Decimal(len("Hello there")) * TTS_PRICE / 1000
    [job] = lab.jobs.jobs.values()
    assert job.kind == "speech" and job.status == "generated"


@needs_ffmpeg
def test_the_other_known_model_gets_its_own_request_and_answer(tmp_path: Path) -> None:
    lab = speaking(tmp_path, hands(), model=HEYGEN)
    asyncio.run(ActivityEnvironment().run(say, lab, "Hello there"))
    [sent] = lab.provider.submits
    assert sent.body is not None and set(sent.body) == {
        "text",
        "reference_audio_url",
        "enable_safety_checker",
    }
    assert sent.url.endswith(HEYGEN)


@needs_ffmpeg
def test_a_retry_continues_the_paid_job_and_never_pays_twice(tmp_path: Path) -> None:
    lab = speaking(tmp_path, hands())
    for _ in range(3):  # the same activity, attempted again
        asyncio.run(ActivityEnvironment().run(say, lab, "Hello there"))
    assert len(lab.provider.submits) == len(lab.ledger.reservations) == 1


def test_a_persona_without_a_recording_cannot_be_narrated(tmp_path: Path) -> None:
    no_clip = make_persona(partial_module(voice=VOICE), content_mode="creative")
    lab = speaking(tmp_path, no_clip)
    assert asyncio.run(lab.client.can_narrate(no_clip)) is False
    with pytest.raises(StepFailed, match="can't be narrated"):
        asyncio.run(ActivityEnvironment().run(say, lab, "Hello"))
    assert lab.provider.submits == []


def test_without_a_tts_model_nothing_is_spoken_and_nothing_is_paid(
    tmp_path: Path,
) -> None:
    lab = MediaLab(tmp_path, hands(), fal_provider())
    lab.add_asset(CLIP)
    assert lab.client.speaks is False
    assert asyncio.run(lab.client.can_narrate(hands())) is False
    with pytest.raises(StepFailed, match="tts model"):
        asyncio.run(ActivityEnvironment().run(say, lab, "Hello"))
    assert lab.provider.submits == [] and lab.ledger.reservations == {}


def test_a_persona_that_can_speak_can_narrate(tmp_path: Path) -> None:
    lab = speaking(tmp_path, hands())
    assert lab.client.speaks
    assert asyncio.run(lab.client.can_narrate(hands())) is True
    assert asyncio.run(lab.client.can_narrate(faceless())) is True


def test_embodied_personas_keep_the_providers_own_narration(tmp_path: Path) -> None:
    embodied = make_persona(embodied_module(voice=VOICE_WITH_CLIP))
    lab = speaking(tmp_path, embodied)
    assert lab.client._can_speak(embodied) is False


def test_a_tts_model_must_have_a_price_to_start(tmp_path: Path) -> None:
    from tests.media_fakes import media_prices

    priced = media_prices("fal")  # no entry for the tts model
    with pytest.raises(UnknownPrice, match=F5):
        MediaLab(tmp_path, hands(), fal_provider(), tts=F5, prices=priced)


def test_a_model_we_have_no_request_for_is_refused_before_anything_is_paid(
    tmp_path: Path,
) -> None:
    lab = speaking(tmp_path, hands(), model="fal-ai/lux-tts")
    with pytest.raises(StepFailed, match="no request for the tts model"):
        asyncio.run(ActivityEnvironment().run(say, lab, "Hello"))
    assert lab.provider.submits == []


# --- What code adds to the provider's file ---


def narrated(**changes: Any) -> GenerationSpec:
    return video(
        audio="narration",
        narration_script="A calm voice over the scene.",
        voice=VOICE_WITH_CLIP,
        **changes,
    )


def mp4(tmp_path: Path, seconds: float = 5) -> bytes:
    return make_video(tmp_path / "provider.mp4", seconds=seconds).read_bytes()


@needs_ffmpeg
def test_a_video_of_a_persona_the_provider_cannot_narrate_is_narrated_by_code(
    tmp_path: Path,
) -> None:
    persona = hands()
    lab = speaking(tmp_path, persona, video=True)
    lab.provider.files = [
        mp4(tmp_path),
        lab.provider.files[0],
    ]  # the video, then speech
    uri = attempt(lab, narrated())

    video_request, speech_request = lab.provider.submits
    assert video_request.body is not None
    assert "A calm voice" not in str(
        video_request.body
    )  # the provider never gets the words
    assert video_request.body["generate_audio"] is True  # ambient sound
    assert speech_request.body is not None
    assert speech_request.body["gen_text"] == "A calm voice over the scene."
    stored = lab.storage.path(uri)
    assert set(streams(stored)) == {"video", "audio"}  # narrated
    assert len(lab.ledger.reservations) == 2


@needs_ffmpeg
def test_a_retry_after_the_video_was_paid_does_not_pay_for_speech_twice(
    tmp_path: Path,
) -> None:
    lab = speaking(tmp_path, hands(), video=True)
    speech = lab.provider.files[0]
    # Attempt 1: the video, then speech that can't be read. Attempt 2 downloads the
    # video again (it is not kept until it is finished), and the speech.
    video_file = mp4(tmp_path)
    lab.provider.files = [video_file, b"not audio", video_file, speech]
    with pytest.raises(StepFailed):  # the first speech file can't be read
        attempt(lab, narrated())
    assert len(lab.provider.submits) == 2
    uri = attempt(lab, narrated())  # the same activity again
    assert uri.startswith("media://")
    assert len(lab.provider.submits) == 2  # nothing paid again
    assert len(lab.ledger.reservations) == 2


@needs_ffmpeg
def test_a_video_without_narration_gets_no_speech_job(tmp_path: Path) -> None:
    lab = MediaLab(tmp_path, hands(), fal_provider(files=[mp4(tmp_path)]), tts=F5)
    lab.add_asset(CLIP)
    attempt(lab, video())
    assert len(lab.provider.submits) == 1


@needs_ffmpeg
def test_the_overlay_is_drawn_on_the_providers_file_before_it_is_kept(
    tmp_path: Path,
) -> None:
    persona = faceless(overlay_template={"signature_text": "@nova"})
    lab = MediaLab(tmp_path, persona, fal_provider())
    source = mp4(tmp_path)
    lab.provider.files = [source]
    spec = video(
        overlay=OverlayText(title="Why it spins", source_line="Source: nasa.gov")
    )
    uri = attempt(lab, spec)
    stored = lab.storage.path(uri)
    assert differs(frame(tmp_path / "provider.mp4", 0.5), frame(stored, 0.5))
    assert streams(stored)["video"]["codec_name"] == "h264"


@needs_ffmpeg
def test_a_plain_file_is_kept_exactly_as_the_provider_made_it(tmp_path: Path) -> None:
    lab = MediaLab(tmp_path, faceless(), fal_provider())
    lab.provider.files = [MP4]
    uri = attempt(lab, video())
    assert (
        lab.storage.path(uri).read_bytes() == MP4
    )  # no overlay, no narration: untouched


@needs_ffmpeg
def test_an_overlay_on_a_picture_keeps_it_a_picture(tmp_path: Path) -> None:
    persona = faceless(overlay_template={})
    lab = MediaLab(
        tmp_path,
        persona,
        fal_provider(
            result=[answer(200, {"images": [{"url": "https://v3.fal.media/i.png"}]})]
        ),
    )
    lab.provider.files = [make_png(tmp_path / "p.png", "72x128").read_bytes()]
    uri = attempt(lab, image(overlay=OverlayText(title="Hello")))
    assert uri.endswith(".png")
    assert ffmpeg.size(lab.storage.path(uri)) == (72, 128)


# --- Narration length ---


@needs_ffmpeg
@pytest.mark.parametrize(
    ("video_s", "audio_s", "pace", "expected"),
    [
        (
            5,
            2,
            "medium",
            5.0,
        ),  # the video is longer: the voice ends, the picture goes on
        (2, 4, "medium", 4.0),  # the voice is longer: the last frame is held
        (2, 4, "fast", 3.6),  # faster speech is shorter (4 / 1.1)
        (2, 4, "slow", 4.35),  # slower is longer (4 / 0.92)
    ],
)
def test_narration_and_video_end_together(
    tmp_path: Path, video_s: float, audio_s: float, pace: str, expected: float
) -> None:
    source = make_video(tmp_path / "v.mp4", seconds=video_s)
    speech = make_wav(tmp_path / "a.wav", audio_s)
    target = tmp_path / "out.mp4"
    ffmpeg.mux_narration(source, speech, pace, target)
    assert duration(target) == pytest.approx(expected, abs=0.25)
    assert set(streams(target)) == {"video", "audio"}


@needs_ffmpeg
def test_a_providers_own_sound_is_replaced_by_the_narration(tmp_path: Path) -> None:
    source = make_video(tmp_path / "v.mp4", seconds=3, audio=True)
    speech = make_wav(tmp_path / "a.wav", 1)
    target = tmp_path / "out.mp4"
    ffmpeg.mux_narration(source, speech, "medium", target)
    assert streams(target)["audio"]["codec_name"] == "aac"


# --- The safeguards in prompts ---


def test_every_kind_of_character_needs_its_own_safeguard_in_the_prompt(
    tmp_path: Path,
) -> None:
    animal = make_persona(embodied_module(character_kind="animal"))
    lab = MediaLab(tmp_path, animal, fal_provider())
    for prompt in ("a fox", f"a fox ({FICTIONAL_PERSON})"):
        with pytest.raises(StepFailed, match="character is fictional"):
            attempt(lab, video(prompt=prompt))
    assert lab.provider.submits == [] and lab.ledger.reservations == {}


def test_the_animal_safeguard_lets_the_job_through(tmp_path: Path) -> None:
    animal = make_persona(embodied_module(character_kind="animal"))
    lab = MediaLab(tmp_path, animal, fal_provider(files=[MP4]))
    lab.add_asset(f"assets/personas/{HANDLE}/front.png")
    lab.add_asset(f"assets/personas/{HANDLE}/side.png")
    lab.add_asset(f"assets/personas/{HANDLE}/kitchen.png")
    refs = animal.module.model_dump()["reference_images"]
    assert attempt(
        lab, video(prompt=f"a fox ({FICTIONAL_CHARACTER})", reference_images=refs)
    )
    assert len(lab.provider.submits) == 1


def test_a_human_still_needs_the_fictional_person_words(tmp_path: Path) -> None:
    human = make_persona(embodied_module())
    lab = MediaLab(tmp_path, human, fal_provider())
    with pytest.raises(StepFailed, match="character is fictional"):
        attempt(lab, video(prompt=f"a chef ({FICTIONAL_CHARACTER})"))


def test_a_mascot_needs_the_character_safeguard_but_hands_do_not(
    tmp_path: Path,
) -> None:
    mascot = make_persona(
        partial_module(presence_type="mascot"), content_mode="creative"
    )
    lab = MediaLab(tmp_path, mascot, fal_provider(files=[MP4]))
    with pytest.raises(StepFailed, match="character is fictional"):
        attempt(lab, video(prompt="a cheerful blob"))
    assert attempt(lab, video(prompt=f"a blob ({FICTIONAL_CHARACTER})"))
    plain = MediaLab(tmp_path / "x", hands(), fal_provider(files=[MP4]))
    assert attempt(plain, video(prompt="two hands kneading dough"))


# --- Style references for faceless images ---


def test_style_references_are_sent_as_style_never_as_a_character(
    tmp_path: Path,
) -> None:
    style = f"assets/personas/{HANDLE}/style.png"
    persona = faceless(style_reference_images=[style])
    lab = MediaLab(
        tmp_path,
        persona,
        fal_provider(
            result=[answer(200, {"images": [{"url": "https://v3.fal.media/i.png"}]})],
            files=[b"\x89PNG\r\n\x1a\n image"],
        ),
    )
    lab.add_asset(style, b"\x89PNG\r\n\x1a\n style")
    spec = image(reference_images=(style,), reference_role="style")
    attempt(lab, spec)
    [sent] = lab.provider.submits
    assert sent.body is not None
    assert "image_urls" in sent.body and len(sent.body["image_urls"]) == 1
    assert "style to match" in sent.body["prompt"]
    assert "main character" not in sent.body["prompt"]
    assert sent.url.endswith("kling-image/o3/image-to-image")


def test_a_spec_cannot_use_images_the_persona_does_not_own() -> None:
    from genai_social.agents.schemas.loop import check_spec_for_persona

    persona = faceless(style_reference_images=[f"assets/personas/{HANDLE}/a.png"])
    ok = image(
        reference_images=(f"assets/personas/{HANDLE}/a.png",), reference_role="style"
    )
    check_spec_for_persona(ok, persona)
    other = image(
        reference_images=(f"assets/personas/{HANDLE}/b.png",), reference_role="style"
    )
    with pytest.raises(ValueError, match="style images"):
        check_spec_for_persona(other, persona)
    as_character = image(reference_images=(f"assets/personas/{HANDLE}/a.png",))
    with pytest.raises(ValueError, match="aren't allowed"):
        check_spec_for_persona(as_character, persona)

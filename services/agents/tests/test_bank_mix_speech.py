"""The bank mix under a voice that speaks almost everywhere (lab 2026-12-24): every music track was
refused, the open music too low and soft words drowned. The mixer now levels the open music as the
QA measures it and ducks as deep as the QA needs, within a floor, dipping where the voice is soft."""

import os
import subprocess
from pathlib import Path

import pytest
from pydantic import ValidationError

from genai_social.music import bank, bankmix
from genai_social.music.config import BankMix, music_config
from genai_social.music.mixer import WINDOW_FRAMES
from tests.music_fakes import make_track, needs_ffmpeg
from tests.test_music_bank import to_mp3

CONFIG = music_config().bank
MIX, QA = CONFIG.mix, CONFIG.qa


def gaps(voice: list[float], music: list[float], duck: bankmix.Duck) -> list[float]:
    """Each window's voice minus music once the duck is applied (a dip lowers all its frames)."""
    down = [0.0] * (len(voice) + WINDOW_FRAMES)
    for a, b, d in duck.dips:
        for f in range(round(a / 0.05), min(len(down), round(b / 0.05))):
            down[f] = max(down[f], d)
    return sorted(
        voice[i] - music[i] - duck.gain_db + min(down[i : i + WINDOW_FRAMES])
        for i in range(len(voice))
    )


def test_a_voice_with_soft_words_gets_the_music_lower_than_the_recipe_and_dips() -> (
    None
):
    # A quick voice at -15 dB, one window in ten soft (-27 dB, as Kling's are); steady music.
    voice = [-27.0 if i % 10 == 0 else -15.0 for i in range(200)]
    music = [-10.0] * 200
    duck = bankmix.plan_duck(voice, music, list(range(200)), True, MIX, QA)
    recipe = -15.0 - MIX.duck_below_voice_db - -10.0
    assert (
        duck.gain_db < recipe
    )  # the recipe's 12 dB leaves the soft words 0 dB over it
    assert duck.below_voice_db <= MIX.duck_floor_below_voice_db
    found = gaps(voice, music, duck)
    assert found[0] >= QA.worst_separation_db + MIX.margin_db - 1e-6
    assert (
        found[int(len(found) * 0.05)] >= QA.worst5_separation_db + MIX.margin_db - 1e-6
    )
    assert sum(found) / len(found) >= QA.mean_separation_db + MIX.margin_db - 1e-6


def test_an_even_voice_keeps_the_recipe_and_no_dips() -> None:
    voice, music = [-15.0] * 100, [-10.0] * 100
    duck = bankmix.plan_duck(voice, music, list(range(100)), True, MIX, QA)
    assert duck.below_voice_db == MIX.duck_below_voice_db and duck.dips == ()


def test_the_bed_never_goes_under_its_floor_and_a_very_soft_stretch_dips_instead() -> (
    None
):
    # A third of the voice is whispered: lowering it all would bury the music.
    voice = [-40.0 if i < 70 else -15.0 for i in range(200)]
    music = [-10.0] * 200
    duck = bankmix.plan_duck(voice, music, list(range(200)), True, MIX, QA)
    assert duck.below_voice_db == pytest.approx(MIX.duck_floor_below_voice_db)
    assert duck.dips and max(d for _, _, d in duck.dips) <= MIX.dip_max_db
    assert duck.dips[0][0] == 0.0  # the whispered stretch is where it dips


def test_a_retry_takes_the_planned_duck_lower() -> None:
    voice = [-27.0 if i % 10 == 0 else -15.0 for i in range(200)]
    music = [-10.0] * 200
    first = bankmix.plan_duck(voice, music, list(range(200)), True, MIX, QA)
    again = bankmix.plan_duck(voice, music, list(range(200)), True, MIX, QA, 2.0)
    assert again.gain_db == pytest.approx(first.gain_db - 2.0)


def test_dips_close_together_are_one_and_the_expression_is_one_where_none() -> None:
    down = [0.0] * 40
    down[5:10] = [3.0] * 5
    down[11:14] = [6.0] * 3
    assert bankmix._dip_stretches(down) == ((0.2, 0.75, 6.0),)
    assert bankmix._dip_expression(()) == "1"
    assert bankmix._dip_expression(((0.2, 0.75, 6.0),)).startswith("max(0\\,1-(0.4988*")


def test_the_open_level_is_the_qas_mean_over_the_open_stretches() -> None:
    levels = [-30.0] * 100 + [-12.0] * 100  # quiet while ducked, loud where it is open
    assert bankmix.open_level(levels, [(5.0, 10.0)], True) == pytest.approx(-12.0)
    assert bankmix.open_level(levels, [], True) is None
    assert bankmix.open_stretches([(0.0, 6.0)], 10.0, MIX) == [
        pytest.approx((6.35, 10.0))
    ]


def test_the_floor_cant_be_above_the_recipe() -> None:
    values = MIX.model_dump() | {"duck_floor_below_voice_db": 10.0}
    with pytest.raises(ValidationError, match="duck_floor_below_voice_db"):
        BankMix.model_validate(values)


def kling_like(path: Path, seconds: float, speaks_until: float) -> Path:
    """A voice that speaks from the first frame to `speaks_until`: 0.6 s at about -13 dB, then
    0.5 s soft at about -37 dB (word ends, breaths), then nothing, as a Kling intro's audio."""
    loud = "if(lt(mod(t\\,1.1)\\,0.6)\\,2.5\\,0.16)"
    level = f"if(lt(t\\,{speaks_until})\\,{loud}\\,0)"
    done = subprocess.run(
        ["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"color=c=black:s=64x64:r=10:d={seconds}",
         "-f", "lavfi", "-i", f"sine=f=300:sample_rate=44100:d={seconds},volume='{level}':eval=frame",
         "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(path)],
        capture_output=True, text=True, check=False,
    )  # fmt: skip
    assert done.returncode == 0, done.stderr
    return path


@pytest.fixture(scope="module")
def loud_song(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, bank.Analysis]:
    folder = tmp_path_factory.mktemp("loud")
    mp3 = to_mp3(
        make_track(folder / "k.wav", 80, bpm=120, rate=11025), folder / "k.mp3"
    )
    return mp3, bank.analyse_file(mp3, CONFIG)


@needs_ffmpeg
@pytest.mark.slow
def test_a_voice_speaking_almost_everywhere_passes_the_qa_on_the_first_mix(
    tmp_path: Path, loud_song: tuple[Path, bank.Analysis]
) -> None:
    mp3, found = loud_song
    video = kling_like(tmp_path / "intro.mp4", 15, 12.8)
    report = bankmix.mix_bank(
        video, mp3, tmp_path / "out.mp4", track=found, cuts=(),
        timeline=[(0.05, 15.0)], speaks=True, config=CONFIG,
    )  # fmt: skip
    assert report.ok, report.failures()
    assert report.dips > 0  # the soft halves dip
    assert report.bed_below_voice_db is not None
    assert report.bed_below_voice_db <= MIX.duck_floor_below_voice_db
    assert "music alone, open (dB)" in report.checks  # the tail after the voice is open


# The lab's own files are never in git (the bank's tracks, a genial's intro): this runs only
# where they are, e.g.
#   GENAI_BANK_SAMPLES="$HOME/Music/genials-bank/2 sunny" GENAI_INTRO_SAMPLE=/path/intro.mp4 \
#     uv run pytest tests/test_bank_mix_speech.py -m slow
LAB_TRACKS = (
    "bombinsound-vlog-version-1-537788.mp3",
    "monume-gameplay-shorts-636280.mp3",
    "kulakovka-positive-funk-277922.mp3",
)


@needs_ffmpeg
@pytest.mark.slow
@pytest.mark.skipif(
    not (os.environ.get("GENAI_BANK_SAMPLES") and os.environ.get("GENAI_INTRO_SAMPLE")),
    reason="needs the lab's tracks and an intro (GENAI_BANK_SAMPLES, GENAI_INTRO_SAMPLE)",
)
@pytest.mark.parametrize("name", LAB_TRACKS)
def test_the_labs_three_tracks_pass_under_a_real_intro(
    tmp_path: Path, name: str
) -> None:
    track = Path(os.environ["GENAI_BANK_SAMPLES"]) / name
    video = Path(os.environ["GENAI_INTRO_SAMPLE"])
    found = bank.analyse_file(track, CONFIG, "sunny")
    seconds = bankmix.probe_seconds(video)
    report = bankmix.mix_bank(
        video, track, tmp_path / "out.mp4", track=found, cuts=(),
        timeline=[(0.05, seconds)], speaks=True, config=CONFIG,
    )  # fmt: skip
    assert report.ok, report.failures()

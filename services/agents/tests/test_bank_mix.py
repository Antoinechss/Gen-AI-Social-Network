"""The bank mix, the choice and the service (ADR 0057): real ffmpeg, synthetic audio, no model."""

import asyncio
import subprocess
from collections import Counter
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import UUID, uuid4

import pytest

from genai_social.media.storage import LocalMediaStorage
from genai_social.music import bank, bankmix
from genai_social.music.audio import AudioError, decode_mono, frame_db
from genai_social.music.bank import Analysis, BankTrack
from genai_social.music.bank_service import (
    BankEmpty,
    BankFirstMusic,
    BankMusicService,
    BankUseRecord,
)
from genai_social.music.choice import BankUsed, choose
from genai_social.music.config import music_config
from genai_social.music.mixer import Shot
from genai_social.music.service import MixedVideo, MixRequest, MusicFailed
from tests.factories import embodied_module, make_persona
from tests.music_fakes import make_track, make_video, needs_ffmpeg
from tests.test_music_bank import to_mp3

CONFIG = music_config().bank
NOW = datetime(2026, 12, 17, 12, tzinfo=UTC)


def analysis(**changes: object) -> Analysis:
    base = {
        "seconds": 120.0, "bpm": 120.0, "phase_s": 0.5, "lufs": -12.0, "true_peak_db": -0.5,
        "bar_db": (-30.0,) * 4 + (-12.0,) * 56, "strong": ((8.5, 120.5),),
        "starts": (8.5, 20.5),
    }  # fmt: skip
    return Analysis(**{**base, **changes})  # type: ignore[arg-type]


def track(mood: str = "party", name: str = "t", energy: str | None = None) -> BankTrack:
    return BankTrack(
        id=uuid4(), mood=mood, source_name=f"{name}.mp3", sha256=uuid4().hex * 2,
        media_uri="media://x", analysis=analysis(), created_at=NOW, energy=energy,
    )  # fmt: skip


def test_a_strong_bar_lands_on_the_cut_and_the_video_never_starts_in_the_intro() -> (
    None
):
    found, aligned = bankmix.pick_offset(analysis(), 25.0, 8.0, CONFIG)
    assert (
        aligned and found >= 8.5
    )  # inside the strong section, never the track's first bars
    bar = 2.0
    assert (found + 8.0 - 0.5) % bar == pytest.approx(0, abs=1e-3) or (
        found + 8.0 - 0.5
    ) % bar == pytest.approx(bar, abs=1e-3)
    assert found == pytest.approx(
        12.5
    )  # the best start (20.5) on the cut at 8 s... 20.5 - 8


def test_with_no_cut_the_best_start_plays_at_the_first_frame() -> None:
    assert bankmix.pick_offset(analysis(), 25.0, None, CONFIG) == (8.5, False)


def test_a_track_without_a_beat_lands_a_swell_on_the_cut_never_in_its_intro() -> None:
    # 0.5 s blocks: quiet, a swell at 20 s and one at 40 s; strong is all of it after the intro.
    blocks = (-30.0,) * 40 + (-18.0,) * 40 + (-30.0,) * 160
    no_beat = analysis(
        bpm=0.0, phase_s=0.0, bar_db=blocks, strong=((8.0, 120.0),), starts=(20.0, 40.0)
    )
    assert bankmix.pick_offset(no_beat, 25.0, 6.0, CONFIG) == (14.0, True)
    # A cut too late for the first swell to be after the intro: the next one.
    assert bankmix.pick_offset(no_beat, 25.0, 15.0, CONFIG) == (25.0, True)
    assert bankmix.pick_offset(no_beat, 25.0, None, CONFIG) == (20.0, False)


def test_a_track_without_room_for_the_video_is_refused() -> None:
    with pytest.raises(AudioError, match="no strong start"):
        bankmix.pick_offset(
            analysis(seconds=30.0, strong=((8.5, 30.0),)), 25.0, None, CONFIG
        )


def test_the_gain_follows_the_speech_down_fast_and_up_on_the_cut() -> None:
    expression = bankmix._gain_expression([(0.0, 8.35)], (8.0, 16.0), CONFIG.mix)
    assert "clip((t--0.250)/0.25" in expression  # already down when the voice starts
    assert (
        "clip((8.700-t)/0.35" in expression
    )  # the rise ends 0.35 s after the speech did, the cut being just before
    assert bankmix._gain_expression([], (8.0,), CONFIG.mix) == "0"
    later = bankmix._gain_expression(
        [(1.0, 5.0)], (8.0,), CONFIG.mix
    )  # the next cut is far
    assert "clip((5.350-t)/0.35" in later


def used(t: BankTrack, persona: UUID, minutes: int) -> BankUsed:
    return BankUsed(t.id, persona, NOW - timedelta(minutes=minutes))


def test_a_genial_never_gets_what_it_or_anyone_used_recently() -> None:
    mine, other = uuid4(), uuid4()
    tracks = [track("party", f"p{n}") for n in range(12)]
    uses = [used(tracks[n], mine, 100 - n) for n in range(5)]  # its last 5
    uses += [
        used(tracks[5 + n], other, 50 - n) for n in range(3)
    ]  # the last 3 of anyone
    got = choose(
        tracks, uses, persona_id=mine, mood="party", work_key="a", config=CONFIG
    )
    assert (
        got is not None and got.track.id in {t.id for t in tracks[8:]} and not got.note
    )
    assert (
        choose(tracks, uses, persona_id=mine, mood="party", work_key="a", config=CONFIG)
        == got
    )


def test_an_empty_mood_takes_the_closest_one_and_a_used_up_bank_relaxes_the_rules() -> (
    None
):
    mine = uuid4()
    only_sunny = [track("sunny", "s1"), track("sunny", "s2")]
    got = choose(
        only_sunny, [], persona_id=mine, mood="party", work_key="k", config=CONFIG
    )
    assert got is not None and got.mood == "sunny" and "no free party track" in got.note
    uses = [used(only_sunny[0], mine, 30), used(only_sunny[1], mine, 20)]
    again = choose(
        only_sunny, uses, persona_id=mine, mood="party", work_key="k", config=CONFIG
    )
    assert again is not None and again.track.id == only_sunny[0].id  # used longest ago
    assert "relaxed" in again.note
    assert (
        choose([], [], persona_id=mine, mood="party", work_key="k", config=CONFIG)
        is None
    )
    skipped = choose(only_sunny, [], persona_id=mine, mood="party", work_key="k", config=CONFIG, skip={t.id for t in only_sunny})  # fmt: skip
    assert skipped is None


def test_the_choice_takes_the_mood_and_energy_then_the_nearest_energy_then_the_closest_mood() -> (
    None
):
    mine = uuid4()
    calm, high = track("party", "calm", "calm"), track("party", "high", "high")
    medium = track("party", "medium", "medium")
    sunny_high = track("sunny", "sunny", "high")
    bank_ = [calm, high, medium, sunny_high]

    def pick(energy: str | None, uses: list[BankUsed] = [], tracks=bank_):  # type: ignore[no-untyped-def]  # noqa: B006
        return choose(tracks, uses, persona_id=mine, mood="party", work_key="k",
                      config=CONFIG, energy=energy)  # fmt: skip

    got = pick("high")
    assert (
        got is not None
        and got.track.id == high.id
        and got.energy == "high"
        and not got.note
    )
    # High is used: the nearest energy of the same mood, before a high track of another mood.
    got = pick("high", [used(high, mine, 10)])
    assert got is not None and got.track.id == medium.id and got.mood == "party"
    assert "no free high party track: a medium one" in got.note
    # Calm then medium are used: high is the farthest, but it is still party.
    got = pick("calm", [used(calm, mine, 10), used(medium, mine, 9)])
    assert got is not None and got.track.id == high.id
    # No party track left at all: the closest mood, its nearest energy first.
    got = pick(
        "high", [used(t, mine, 10 - n) for n, t in enumerate((calm, high, medium))]
    )
    assert got is not None and got.track.id == sunny_high.id and got.mood == "sunny"
    # Without an energy (the intro, older plans): every energy is as good, as before.
    assert pick(None) is not None


def test_a_track_from_before_energy_is_measured_when_it_is_chosen() -> None:
    fast_loud = track(
        "party", "old"
    )  # 120 BPM, strong bars at -12 dB: medium by default
    assert fast_loud.energy is None
    assert bank.energy_of(fast_loud, CONFIG) == bank.measured_energy(
        fast_loud.analysis, CONFIG
    )
    got = choose([fast_loud], [], persona_id=uuid4(), mood="party", work_key="k",
                 config=CONFIG, energy="high")  # fmt: skip
    assert got is not None and got.energy == bank.measured_energy(
        fast_loud.analysis, CONFIG
    )


def test_the_choice_spreads_over_the_bank() -> None:
    tracks = [track("funny", f"f{n}") for n in range(6)]
    seen: Counter[str] = Counter()
    uses: list[BankUsed] = []
    for n in range(12):
        persona = uuid4()
        got = choose(
            tracks,
            uses,
            persona_id=persona,
            mood="funny",
            work_key=f"w{n}",
            config=CONFIG,
        )
        assert got is not None
        seen[got.track.source_name] += 1
        uses.insert(0, BankUsed(got.track.id, persona, NOW + timedelta(minutes=n)))
    assert set(seen.values()) == {
        2
    }  # each track twice: the one used longest ago comes next


@pytest.fixture(scope="module")
def song(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, Analysis]:
    folder = tmp_path_factory.mktemp("bankmix")
    mp3 = to_mp3(
        make_track(folder / "k.wav", 80, bpm=120, rate=11025),
        folder / "k.mp3",
        quiet_intro_s=10,
    )
    return mp3, bank.analyse_file(mp3, CONFIG)


def level(path: Path, a: float, b: float) -> float:
    levels = frame_db(decode_mono(path, 16000), 16000, 0.05)
    window = levels[int(a / 0.05) : int(b / 0.05)]
    return sum(window) / len(window)


@needs_ffmpeg
def test_music_ducks_under_the_voice_and_opens_on_the_cut(
    tmp_path: Path, song: tuple[Path, Analysis]
) -> None:
    mp3, found = song
    video = make_video(tmp_path / "v.mp4", 25, [(0.0, 8.0)])
    out = tmp_path / "out.mp4"
    report = bankmix.mix_bank(
        video, mp3, out, track=found, cuts=(8.0, 16.0), timeline=[(0.05, 8.9)], speaks=True, config=CONFIG
    )  # fmt: skip
    assert report.ok, report.failures()
    assert report.cut_s == 8.0 and report.music_start_s is not None
    line = (report.music_start_s + 8.0 - found.phase_s) / found.bar_s
    assert (
        abs(line - round(line)) * found.bar_s < 0.08
    )  # a bar line of the track is on the cut
    assert found.strong[0][0] - 1e-6 <= report.music_start_s  # never the intro
    assert level(out, 9.0, 12.0) > level(out, 2.0, 6.0) - 20  # open after the cut ...
    assert level(out, 9.0, 12.0) > -22  # ... and clearly there
    assert report.checks["duck depth in speech (dB)"].value >= 6
    assert (
        report.checks["voice minus music, mean (dB)"].value
        >= CONFIG.qa.mean_separation_db
    )
    assert level(out, 24.7, 25.0) < level(out, 20.0, 23.0) - 6  # the 0.4 s fade out


@needs_ffmpeg
def test_when_nobody_speaks_the_music_is_there_from_the_first_frame(
    tmp_path: Path, song: tuple[Path, Analysis]
) -> None:
    mp3, found = song
    video = make_video(tmp_path / "v.mp4", 25, [])
    out = tmp_path / "out.mp4"
    report = bankmix.mix_bank(
        video,
        mp3,
        out,
        track=found,
        cuts=(8.0,),
        timeline=[],
        speaks=False,
        config=CONFIG,
    )
    assert report.ok, report.failures()
    assert (
        level(out, 0.15, 0.45) > level(out, 5.0, 8.0) - 6
    )  # no fade in (the encoder's first 0.1 s aside)
    assert report.speech == [] and report.cut_s is None


class FakeBankStore:
    def __init__(self, tracks: list[BankTrack]) -> None:
        self._tracks, self.uses = tracks, list[BankUseRecord]()

    async def tracks(self) -> list[BankTrack]:
        return self._tracks

    async def recent_uses(self, limit: int) -> list[BankUsed]:
        return [BankUsed(u.track_id, u.persona_id, u.created_at) for u in self.uses][
            -limit:
        ]

    async def use_for(self, persona_id: UUID, used_for: str) -> BankUseRecord | None:
        return next(
            (
                u
                for u in self.uses
                if (u.persona_id, u.used_for) == (persona_id, used_for)
            ),
            None,
        )

    async def add_use(self, use: BankUseRecord) -> bool:
        self.uses.append(use)
        return True


class Lab:
    def __init__(
        self,
        folder: Path,
        song: tuple[Path, Analysis],
        moods: tuple[str, ...] = ("party", "party"),
    ) -> None:
        mp3, found = song
        self.storage = LocalMediaStorage(folder / "media")
        self.folder, self.persona = folder, make_persona(embodied_module())
        tracks = []
        for n, mood in enumerate(moods):
            with self.storage.incoming() as incoming:
                incoming.write_bytes(mp3.read_bytes())
                uri = self.storage.save(incoming, f"{uuid4()}.mp3")
            tracks.append(
                BankTrack(
                    uuid4(), mood, f"song{n}.mp3", uuid4().hex * 2, uri, found, NOW
                )
            )
        self.store = FakeBankStore(tracks)
        self.service = BankMusicService(
            config=music_config(), store=self.store, storage=self.storage
        )
        self.n = 0

    def request(self, key: str, mood: str = "party") -> MixRequest:
        self.n += 1
        path = make_video(self.folder / f"v{self.n}.mp4", 25, [(0.0, 8.0)])
        with self.storage.incoming() as incoming:
            incoming.write_bytes(path.read_bytes())
            uri = self.storage.save(incoming, f"{uuid4()}.mp4")
        shots = (Shot(0, 8, True), Shot(8, 8, False), Shot(16, 9, False))
        return MixRequest(
            self.persona, uri, shots, True, "playful", key, bank_mood=mood
        )


@needs_ffmpeg
def test_a_video_gets_a_track_the_master_is_kept_and_a_retried_run_gets_the_same_mix(
    tmp_path: Path, song: tuple[Path, Analysis]
) -> None:
    lab = Lab(tmp_path, song)
    request = lab.request("run-1")
    mixed = asyncio.run(lab.service.add_music(request))
    assert mixed.uri != request.video_uri and mixed.master_uri != mixed.uri
    assert (
        lab.storage.path(mixed.master_uri).read_bytes()
        == lab.storage.path(request.video_uri).read_bytes()
    )
    assert len(lab.store.uses) == 1 and lab.store.uses[0].used_for == "run-1"
    assert asyncio.run(lab.service.add_music(request)) == MixedVideo(
        mixed.uri, mixed.master_uri, mixed.track_id, lab.store.uses[0].start_s
    )
    assert len(lab.store.uses) == 1
    second = asyncio.run(lab.service.add_music(lab.request("run-2")))
    assert second.track_id != mixed.track_id  # the first was just used: the other one


@needs_ffmpeg
def test_an_empty_bank_hands_over_to_the_generated_music_if_there_is_one(
    tmp_path: Path, song: tuple[Path, Analysis]
) -> None:
    lab = Lab(tmp_path, song, moods=())
    request = lab.request("run-1")
    with pytest.raises(BankEmpty):
        asyncio.run(lab.service.add_music(request))

    class Generated:
        async def add_music(self, request: MixRequest) -> MixedVideo:
            return MixedVideo("media://g.mp4", "media://m.mp4", uuid4(), 0.0)

    got = asyncio.run(BankFirstMusic(lab.service, Generated()).add_music(request))
    assert got.uri == "media://g.mp4"
    with pytest.raises(MusicFailed):
        asyncio.run(BankFirstMusic(lab.service, None).add_music(request))


@needs_ffmpeg
def test_the_preview_reads_cuts_and_speech_from_the_video_and_touches_nothing_else(
    tmp_path: Path, song: tuple[Path, Analysis]
) -> None:
    from genai_social.music.preview import preview, scene_cuts

    video = tmp_path / "two.mp4"
    subprocess.run(
        ["ffmpeg", "-v", "error", "-y",
         "-f", "lavfi", "-i", "color=c=red:s=64x64:r=10:d=8", "-f", "lavfi", "-i", "color=c=blue:s=64x64:r=10:d=17",
         "-f", "lavfi", "-i", "sine=f=300:sample_rate=44100:d=25,volume='2.5*between(t\\,0\\,8)':eval=frame",
         "-filter_complex", "[0:v][1:v]concat=n=2:v=1:a=0[v]", "-map", "[v]", "-map", "2:a",
         "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(video)],
        check=True,
    )  # fmt: skip
    assert scene_cuts(video) == pytest.approx((8.0,), abs=0.15)
    said: list[str] = []
    out = tmp_path / "preview.mp4"
    before = sorted(p.name for p in tmp_path.iterdir())
    report = preview(video, song[0], out, CONFIG, said.append)
    assert report.ok and out.is_file() and report.cut_s == pytest.approx(8.0, abs=0.15)
    assert sorted(p.name for p in tmp_path.iterdir()) == sorted(
        [*before, "preview.mp4"]
    )
    assert (
        any("a strong bar on the cut" in line for line in said)
        and "passes the QA" in said[-1]
    )


def test_a_beatless_tracks_level_is_its_swells_not_its_fades() -> None:
    # Hits at -10 dB fading to -40: the average is far down, the swells are what is heard.
    levels = [-10.0] * 10 + [-40.0] * 90
    assert bankmix.swell_db(levels) == -10.0
    assert bankmix.swell_db([-20.0]) == -20.0


@needs_ffmpeg
def test_a_beatless_track_is_levelled_on_its_swells_and_passes_the_same_qa(
    tmp_path: Path,
) -> None:
    from tests.test_music_bank import hits

    mp3 = hits(tmp_path / "hits.mp3")
    found = bank.analyse_file(mp3, CONFIG, "emotional")
    assert not found.beat
    report = bankmix.mix_bank(
        make_video(tmp_path / "v.mp4", 25, []), mp3, tmp_path / "out.mp4",
        track=found, cuts=(), timeline=[], speaks=False, config=CONFIG,
    )  # fmt: skip
    assert report.music_start_s in found.starts
    open_level = report.checks["music alone, open (dB)"]
    assert open_level.ok, open_level

"""config/music.toml: the closed vocabulary, the pool's rules, the mix recipe and its QA limits."""

import os
import tomllib
from functools import lru_cache
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, model_validator

SERVICE_ROOT = Path(__file__).resolve().parents[3]

DEFAULT_PATH = SERVICE_ROOT / "config" / "music.toml"


class _Strict(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class Genre(_Strict):
    base: str
    bpm_min: int = Field(gt=0)
    bpm_max: int = Field(gt=0)
    keys: tuple[str, ...] = Field(min_length=1)
    feel: str
    length: str
    avoid: str

    @model_validator(mode="after")
    def _order(self) -> "Genre":
        if self.bpm_min > self.bpm_max:
            raise ValueError("bpm_min is above bpm_max")
        return self


class Family(_Strict):
    instruments: str


class Pool(_Strict):
    videos_per_track: int = Field(ge=1)
    active_tracks: int = Field(ge=1)
    margin_s: float = Field(ge=0)
    min_track_s: float = Field(gt=0)
    max_bar_spread_db: float = Field(gt=0)
    attempts: int = Field(ge=1)


class Mix(_Strict):
    bed_lufs: float
    music_only_bed_lufs: float
    duck_db: float = Field(gt=0)
    swell_db: float = Field(ge=0)
    silent_min_s: float = Field(gt=0)
    fade_in_s: float = Field(ge=0)
    fade_out_s: float = Field(ge=0)
    final_lufs: float
    true_peak_db: float
    highpass_hz: int = Field(gt=0)
    pocket_hz: int = Field(gt=0)
    pocket_db: float
    speech_db: float
    merge_gap_s: float = Field(ge=0)
    pre_s: float = Field(ge=0)
    post_s: float = Field(ge=0)
    timeline_extra_s: float = Field(ge=0)
    retries: tuple[tuple[float, float, float], ...] = ()
    """What a mix the QA refused is mixed again with, in turn: (bed dB, duck dB, true peak dB)
    added to the settings above."""
    dense_share: float = Field(default=0.55, gt=0, le=1)
    """Speech over this share of the video: the strongest retry follows the first mix."""


class Qa(_Strict):
    bed_lufs: tuple[float, float]
    mean_separation_db: float
    worst5_separation_db: float
    worst_separation_db: float
    duck_depth_db: float
    final_lufs: tuple[float, float]
    true_peak_max_db: float
    min_speaking_windows: int = Field(ge=1)


class BankMix(_Strict):
    final_lufs: float
    true_peak_db: float
    open_lufs: float
    duck_below_voice_db: float = Field(gt=0)
    duck_floor_below_voice_db: float = Field(gt=0)
    """The music under speech is never set further than this under the voice: it stays heard."""
    dip_max_db: float = Field(ge=0)
    """Where the voice is soft, the music dips this much more at most."""
    margin_db: float = Field(ge=0)
    """What the planned duck keeps to spare over each of the QA's limits."""
    duck_lowpass_hz: int = Field(gt=0)
    duck_down_s: float = Field(gt=0)
    duck_up_s: float = Field(gt=0)
    fade_out_s: float = Field(ge=0)
    speech_db: float
    merge_gap_s: float = Field(ge=0)
    pre_s: float = Field(ge=0)
    post_s: float = Field(ge=0)
    timeline_extra_s: float = Field(ge=0)
    retries: tuple[float, ...] = ()
    """What a mix the QA refused is mixed again with, in turn: dB more under the voice."""
    end_margin_s: float = Field(ge=0)
    cut_snap_s: float = Field(ge=0)

    @model_validator(mode="after")
    def _floor_under_recipe(self) -> "BankMix":
        if self.duck_floor_below_voice_db < self.duck_below_voice_db:
            raise ValueError("duck_floor_below_voice_db is above duck_below_voice_db")
        return self


class BankQa(_Strict):
    open_lufs: tuple[float, float]
    mean_separation_db: float
    worst5_separation_db: float
    worst_separation_db: float
    duck_depth_db: float
    final_lufs: tuple[float, float]
    true_peak_max_db: float
    min_speaking_windows: int = Field(ge=1)


ENERGIES = ("calm", "medium", "high")
"""A track's energy, lowest first (ADR 0057)."""


class Energy(_Strict):
    """How a track's energy is measured from its tempo and its strong sections' level."""

    calm_below_bpm: float
    high_from_bpm: float
    calm_below_db: float
    high_from_db: float

    @model_validator(mode="after")
    def _ordered(self) -> "Energy":
        if not (
            self.calm_below_bpm <= self.high_from_bpm
            and self.calm_below_db <= self.high_from_db
        ):
            raise ValueError(
                "[bank.energy]: each calm limit must be under its high limit"
            )
        return self

    def of(self, bpm: float | None, strong_db: float) -> str:
        """`bpm` None: a track without a steady beat, whose tempo counts no point."""
        points = (
            0
            if bpm is None
            else (bpm >= self.high_from_bpm) - (bpm < self.calm_below_bpm)
        )
        points += (strong_db >= self.high_from_db) - (strong_db < self.calm_below_db)
        return "high" if points > 0 else "calm" if points < 0 else "medium"


def nearest_energies(energy: str) -> tuple[str, ...]:
    """The energy, then the others by distance (the lower one first on a tie)."""
    at = ENERGIES.index(energy)
    return tuple(
        sorted(ENERGIES, key=lambda e: (abs(ENERGIES.index(e) - at), ENERGIES.index(e)))
    )


class NoBeat(_Strict):
    """Tracks without a steady beat (no strong section on a beat grid): only these moods take
    them, and their starts are swells, where the level rises after a quieter stretch."""

    moods: tuple[str, ...]
    intro_s: float = Field(ge=0)
    swell_db: float = Field(gt=0)


class Bank(_Strict):
    moods: tuple[str, ...] = Field(min_length=1)
    intro_mood: str
    own_recent: int = Field(ge=0)
    others_recent: int = Field(ge=0)
    min_seconds: float = Field(gt=0)
    max_seconds: float = Field(gt=0)
    intro_bars: int = Field(ge=0)
    strong_margin_db: float
    strong_min_bars: int = Field(ge=1)
    jump_db: float = Field(ge=0)
    max_starts: int = Field(ge=1)
    room_s: float = Field(gt=0)
    silent_lufs: float
    energy: Energy
    no_beat: NoBeat
    beats: dict[str, str]
    closest: dict[str, tuple[str, ...]]
    mix: BankMix
    qa: BankQa

    @model_validator(mode="after")
    def _names(self) -> "Bank":
        known = set(self.moods)
        named = {self.intro_mood, *self.beats.values(), *self.no_beat.moods}
        for mood, others in self.closest.items():
            named |= {mood, *others}
        if unknown := named - known:
            raise ValueError(f"[bank] names moods that don't exist: {sorted(unknown)}")
        if missing := known - set(self.closest):
            raise ValueError(f"[bank.closest] has no order for {sorted(missing)}")
        return self

    def order(self, mood: str) -> tuple[str, ...]:
        """The mood, then the closest ones in turn."""
        return (mood, *(m for m in self.closest.get(mood, ()) if m != mood))

    def mood_for_beat(self, beat: str | None) -> str:
        return self.beats.get(beat or "", self.moods[0])


class Filter(_Strict):
    phrases: tuple[str, ...]
    artists: tuple[str, ...]


class MusicConfig(_Strict):
    genre: Genre
    families: dict[str, Family] = Field(min_length=1)
    moods: dict[str, str] = Field(min_length=1)
    beats: dict[str, str]
    pool: Pool
    mix: Mix
    qa: Qa
    filter: Filter
    bank: Bank

    @model_validator(mode="after")
    def _beats_name_moods(self) -> "MusicConfig":
        unknown = {m for m in self.beats.values() if m not in self.moods}
        if unknown:
            raise ValueError(f"[beats] names moods that don't exist: {sorted(unknown)}")
        return self

    def mood_for_beat(self, beat: str | None) -> str:
        """The mood of a post's story beat; the first mood for an unknown or missing one."""
        return self.beats.get(beat or "", next(iter(self.moods)))


def load_music_config(path: Path | None = None) -> MusicConfig:
    path = path or Path(os.environ.get("GENAI_MUSIC_CONFIG", DEFAULT_PATH))
    with path.open("rb") as file:
        return MusicConfig.model_validate(tomllib.load(file))


@lru_cache(maxsize=1)
def music_config() -> MusicConfig:
    """The config, read once: it doesn't change while a worker runs."""
    return load_music_config()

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

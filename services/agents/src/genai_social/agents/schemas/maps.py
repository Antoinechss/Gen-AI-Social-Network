"""What a code-rendered map shows. Names are checked against the map data
(media/geo.py) when the spec is written, so a model can only pick what exists."""

from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from genai_social.agents.schemas.overlay import MAX_LABEL_CHARS, MAX_LABELS

MAX_REGIONS = 6
MAX_PLACES = 6
MAX_BOUNDARIES = 3


class TrueSize(BaseModel):
    """Slide one region over another to compare their real sizes: Mercator maps stretch
    what is far from the equator (Greenland looks as big as Africa)."""

    model_config = ConfigDict(frozen=True)

    region: str = Field(description="The country that slides, e.g. 'Greenland'.")
    over: str = Field(
        description="The country or continent it slides over, e.g. 'Africa'."
    )


class TownBoundary(BaseModel):
    """The border of a town or city, from OpenStreetMap (zoomed right in)."""

    model_config = ConfigDict(frozen=True)

    name: str = Field(
        max_length=MAX_LABEL_CHARS,
        description="As OpenStreetMap names it, e.g. 'Baarle-Hertog'.",
    )
    country: str | None = Field(
        default=None,
        description="Two-letter country code that narrows the search, e.g. 'be'.",
    )


class MapSpec(BaseModel):
    """A map to draw. The camera and the timing are decided by code, from what is shown."""

    model_config = ConfigDict(frozen=True)

    regions: tuple[str, ...] = Field(
        default=(),
        max_length=MAX_REGIONS,
        description="Countries (or a continent) to highlight, as in Natural Earth.",
    )
    places: tuple[str, ...] = Field(
        default=(),
        max_length=MAX_PLACES,
        description="Cities to mark, in the order they appear.",
    )
    route: bool = Field(
        default=False, description="Draw a line from each place to the next."
    )
    focus: Literal["auto", "border"] = Field(
        default="auto",
        description="'border': zoom to where the first two regions meet.",
    )
    true_size: TrueSize | None = Field(
        default=None, description="A comparison of real sizes, instead of highlights."
    )
    boundaries: tuple[TownBoundary, ...] = Field(
        default=(),
        max_length=MAX_BOUNDARIES,
        description="Town or city borders to show, zoomed right in.",
    )

    @model_validator(mode="after")
    def _few_names(self) -> Self:
        """Every name gets a label on the map, and a map has room for a few."""
        names = len(self.regions) + len(self.places) + len(self.boundaries)
        if names > MAX_LABELS:
            raise ValueError(
                f"a map names at most {MAX_LABELS} regions, places and towns in all, "
                f"got {names}"
            )
        return self

"""A genial's place, as the map shows it. No imports from the rest of the package: the
ports use it."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Place:
    city: str | None
    """None: only the country is known, and the point is its centre."""
    country: str
    """ISO 3166-1 alpha-2."""
    country_name: str
    latitude: float
    longitude: float

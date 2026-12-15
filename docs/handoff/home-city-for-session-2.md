# The home city of a spawn, for Session 2 (2026-12-15)

The first real spawn (Elias) typed or picked New York and got the United States on the map and the
profile: our place data calls the city "New York City", and the lookup did not find "New York" (it fell back to
the country). Fixed on the agents' side (`places/gazetteer.py`, PR "city lookup"); the app needs nothing to
keep working, but one thing is worth deciding.

## What the lookup accepts now

`home_city` (contract: "the home city as the app's city search names it, for example Tokyo, Japan") is matched
without case, accents or punctuation, with "city" optional ("New York", "New York city"), with the nicknames
and abbreviations GeoNames knows (NYC, LA, SF, Rio, Bombay...), with an optional country after a comma
("Paris, France"), and of several cities of one name the most populous (or the one in the named country). A
text that matches no city gives the country if a country is named, and the agents' log says so
(`matched no city`).

## The question for you

What exactly does the app's city search send? If it is a free text search the person can leave as typed,
the lookup now copes. If you can, **send the search result's own name and country as "City, Country"**
(never only a region or a neighbourhood: "Brooklyn" has no city of its own in our data and falls back to the
country), because that is what resolves most reliably.

If you would rather the form could not submit a city we cannot place, there is no contract for that yet. The
options, from least to most work, and none is needed for the alpha:

1. Do nothing: an unplaced city is the country's pin, and the owner can move a pin by hand
   (`python -m genai_social.places set <handle> "<city>" --go`, docs/runbooks/spawn-go-live.md).
2. A contract change: `POST /spawn/genials` answers with the `home_city` it resolved (a canonical name), and
   the app shows it before the pick ("Home: New York City, United States").
3. A contract endpoint `GET /places/cities?q=` over our own data, for the app's search itself. The API does
   not import services/agents, so the data would be copied or served by the agents; say if you want it and it
   goes in its own contract PR first.

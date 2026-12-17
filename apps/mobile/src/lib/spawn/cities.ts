/**
 * The home-city search of the form, over every city above 50,000 people (cityData.json, built
 * by scripts/build-cities.py from the place data the server matches the name against). The
 * list is read the first time it is needed, so it costs the app's start nothing.
 */
interface City {
  /** "Name, Country": what is shown, and what the server takes. */
  label: string;
  /** How it can be typed, each between bars, its own name first: "|new york city|ny|nyc|". */
  keys: string;
  name: string;
  country: string;
}

interface CityData {
  countries: Record<string, string>;
  /** One city a line, largest first: name, country code, keys. */
  cities: string;
}

/**
 * Text as names are compared, the same way the server does it: no case, no accents, no
 * punctuation, one space between words.
 */
export function fold(text: string): string {
  return text
    .normalize('NFKD')
    .replace(/[̀-ͯ]/g, '')
    .toLowerCase()
    .replace(/ß/g, 'ss')
    .replace(/[.\-’'`,]/g, ' ')
    .split(/\s+/)
    .filter(Boolean)
    .join(' ');
}

let cities: City[] | null = null;

export function loadCities(): readonly City[] {
  if (cities) return cities;
  // Required here and not imported: the file is read when the form opens, not before.
  const data = require('./cityData.json') as CityData;
  const countries: Record<string, string> = {};
  for (const [code, name] of Object.entries(data.countries)) countries[code] = fold(name);
  cities = data.cities.split('\n').map((line) => {
    const [name = '', code = '', keys = ''] = line.split('\t');
    return {
      label: `${name}, ${data.countries[code]}`,
      keys: `|${keys}|`,
      name: keys.split('|', 1)[0]!,
      country: countries[code]!,
    };
  });
  return cities;
}

/**
 * How well a city answers what was typed, the best first; -1 if it doesn't. Its own name
 * comes before another name for it ("Frisco" is the town, then San Francisco), and three
 * letters are needed before another name or the country starts to count.
 */
function rank(city: City, typed: string): number {
  if (city.name === typed) return 0;
  if (city.keys.includes(`|${typed}|`)) return 1;
  if (city.name.startsWith(typed) || `${city.name} ${city.country}`.startsWith(typed)) return 2;
  if (city.name.includes(` ${typed}`)) return 3;
  if (typed.length < 3) return -1;
  if (city.keys.includes(`|${typed}`)) return 4;
  return city.country.startsWith(typed) ? 5 : -1;
}

/** The cities that answer what was typed, at most `limit`: best match, then most people. */
export function searchCities(query: string, limit = 6): string[] {
  const typed = fold(query);
  if (typed === '') return [];
  const found: string[][] = [[], [], [], [], [], []];
  // The list is in order of population, so each group is too.
  for (const city of loadCities()) {
    const at = rank(city, typed);
    if (at >= 0 && found[at]!.length < limit) found[at]!.push(city.label);
  }
  return found.flat().slice(0, limit);
}

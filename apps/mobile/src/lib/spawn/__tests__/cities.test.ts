import { fold, loadCities, searchCities } from '../cities';

// Node's, typed here: the app has no Node types, and needs none. Jest runs in apps/mobile.
const { readFileSync } = jest.requireActual<{
  readFileSync(path: string): { toString(encoding: 'utf8'): string };
}>('fs');
const { gunzipSync } = jest.requireActual<{
  gunzipSync(data: object): { toString(encoding: 'utf8'): string };
}>('zlib');

const PLACES = '../../services/agents/config/places';

/** The server's own data, read as its lookup reads it. */
function serverData() {
  const countries = new Map(
    readFileSync(`${PLACES}/countries.tsv`)
      .toString('utf8')
      .split('\n')
      .filter(Boolean)
      .map((line) => {
        const [code, name] = line.split('\t');
        return [name!, code!];
      }),
  );
  const cities = gunzipSync(readFileSync(`${PLACES}/cities.tsv.gz`))
    .toString('utf8')
    .split('\n')
    .filter(Boolean)
    .map((line) => {
      const [name, ascii, country, , , people, others] = line.split('\t');
      const keys = [fold(name!), fold(ascii || name!), ...(others ? others.split('|') : [])];
      return { name: name!, country: country!, people: Number(people), keys };
    });
  return { countries, cities };
}

describe('the home-city search', () => {
  it('holds every city over 50,000 people, each once', () => {
    const labels = loadCities().map((city) => city.label);
    expect(labels.length).toBeGreaterThan(12_000);
    expect(new Set(labels).size).toBe(labels.length);
  });

  it('only offers what the server’s form takes', () => {
    const refused = /https?:\/\/|www\.|\b[a-z0-9-]+\.(?:com|net|org|io|app|me|co)\b|@/i;
    for (const { label } of loadCities()) {
      expect(label.length).toBeLessThanOrEqual(100);
      expect(label).not.toMatch(refused);
    }
  });

  it('puts the largest first', () => {
    expect(searchCities('Paris')[0]).toBe('Paris, France');
    expect(searchCities('lon')[0]).toBe('London, United Kingdom');
    expect(searchCities('san fr')[0]).toBe('San Francisco, United States');
  });

  it('ignores case and accents', () => {
    expect(searchCities('SAO PAULO')[0]).toBe('São Paulo, Brazil');
    expect(searchCities('bogota')[0]).toBe('Bogotá, Colombia');
    expect(searchCities('reykjavík')[0]).toBe('Reykjavík, Iceland');
  });

  it('knows other names, after a city’s own', () => {
    expect(searchCities('NYC')[0]).toBe('New York City, United States');
    expect(searchCities('Bombay')[0]).toBe('Mumbai, India');
    expect(searchCities('Frisco').slice(0, 2)).toEqual([
      'Frisco, United States',
      'San Francisco, United States',
    ]);
  });

  it('takes a city with its country, and returns nothing for nothing', () => {
    expect(searchCities('lyon france')[0]).toBe('Lyon, France');
    expect(searchCities('Lyon, France')[0]).toBe('Lyon, France');
    expect(searchCities('japan')[0]).toBe('Tokyo, Japan');
    expect(searchCities('  ')).toEqual([]);
    expect(searchCities('zzzz')).toEqual([]);
    expect(searchCities('a', 3)).toHaveLength(3);
  });

  it.each([
    ['Lyon', 'Lyon, France', 'Lyon'],
    ['Nice', 'Nice, France', 'Nice'],
    ['San Francisco', 'San Francisco, United States', 'San Francisco'],
    ['New York', 'New York City, United States', 'New York City'],
  ])('finds %s, and the server’s data gives that city', (typed, label, name) => {
    expect(searchCities(typed)[0]).toBe(label);
    // The server's rule: of the cities in that country known by the name, the largest.
    const { countries, cities } = serverData();
    const [city, country] = label.split(', ');
    const known = cities.filter(
      (c) => c.country === countries.get(country!) && c.keys.includes(fold(city!)),
    );
    expect(known.sort((a, b) => b.people - a.people)[0]!.name).toBe(name);
  });
});

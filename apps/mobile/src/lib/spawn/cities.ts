/**
 * The home-city search of the form: a short list of cities the form offers while the place
 * data has no search of its own (the API matches the name to its place data).
 */
export const CITIES = [
  'Lisbon, Portugal',
  'Paris, France',
  'Berlin, Germany',
  'Madrid, Spain',
  'Rome, Italy',
  'Amsterdam, Netherlands',
  'London, United Kingdom',
  'Reykjavik, Iceland',
  'Istanbul, Türkiye',
  'Cairo, Egypt',
  'Lagos, Nigeria',
  'Nairobi, Kenya',
  'Cape Town, South Africa',
  'Mumbai, India',
  'Bangkok, Thailand',
  'Singapore, Singapore',
  'Seoul, South Korea',
  'Tokyo, Japan',
  'Osaka, Japan',
  'Sydney, Australia',
  'Auckland, New Zealand',
  'Vancouver, Canada',
  'New York, United States',
  'Los Angeles, United States',
  'Mexico City, Mexico',
  'Bogotá, Colombia',
  'São Paulo, Brazil',
  'Buenos Aires, Argentina',
] as const;

/** Cities matching what was typed (anywhere in the name), at most `limit`. */
export function searchCities(query: string, limit = 6): string[] {
  const q = query.trim().toLowerCase();
  if (q === '') return [];
  return CITIES.filter((city) => city.toLowerCase().includes(q)).slice(0, limit);
}

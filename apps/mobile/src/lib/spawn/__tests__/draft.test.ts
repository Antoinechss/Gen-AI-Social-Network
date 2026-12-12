import { EMPTY_DRAFT, firstProblem, type SpawnDraft } from '../draft';
import { CITIES, searchCities } from '../mock';

const VALID: SpawnDraft = {
  name: 'Mochi',
  look: 'A round cat in a scarf',
  personality: 'Warm, calm and endlessly curious',
  voice: 'Soft and poetic',
  story: 'Wakes up in a tea shop',
  city: 'Tokyo, Japan',
  showCredit: true,
  confirmed: true,
};

describe('firstProblem', () => {
  it('accepts a complete draft', () => {
    expect(firstProblem(VALID)).toBeNull();
  });

  it('asks for the first thing missing', () => {
    expect(firstProblem(EMPTY_DRAFT)).toMatch(/Name/);
  });

  it.each([
    ['a name of 1 character', { name: 'M' }, /Name/],
    ['a name of 21 characters', { name: 'x'.repeat(21) }, /Name/],
    ['a look of spaces', { look: '   ' }, /look/],
    ['a look over 400', { look: 'x'.repeat(401) }, /Look/],
    ['no personality', { personality: '' }, /personality/],
    ['a personality of spaces', { personality: '   ' }, /personality/],
    ['a personality over 400', { personality: 'x'.repeat(401) }, /Personality/],
    ['a voice over 80', { voice: 'x'.repeat(81) }, /Voice/],
    ['no voice', { voice: ' ' }, /voice/],
    ['no story', { story: '' }, /story/],
    ['a story over 400', { story: 'x'.repeat(401) }, /Story/],
    ['no city', { city: null }, /city/],
    ['no confirmation', { confirmed: false }, /original/],
  ] as [string, Partial<SpawnDraft>, RegExp][])('refuses %s', (_, change, message) => {
    expect(firstProblem({ ...VALID, ...change })).toMatch(message);
  });

  it('counts a name by its trimmed length', () => {
    expect(firstProblem({ ...VALID, name: ' M ' })).toMatch(/Name/);
    expect(firstProblem({ ...VALID, name: 'x'.repeat(20) })).toBeNull();
  });
});

describe('searchCities', () => {
  it('matches anywhere in the name, ignoring case', () => {
    expect(searchCities('LIS')).toContain('Lisbon, Portugal');
    expect(searchCities('japan')).toEqual(['Tokyo, Japan', 'Osaka, Japan']);
  });
  it('returns nothing for an empty query, and at most the limit', () => {
    expect(searchCities('  ')).toEqual([]);
    expect(searchCities('a', 3)).toHaveLength(3);
    expect(CITIES.length).toBeGreaterThan(20);
  });
});

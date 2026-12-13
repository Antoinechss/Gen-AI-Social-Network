import { EMPTY_DRAFT, GENDERS, firstProblem, type SpawnDraft } from '../draft';
import { CITIES, searchCities } from '../cities';

const VALID: SpawnDraft = {
  name: 'Mochi',
  age: '29',
  gender: 'woman',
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
    ['no age', { age: '' }, /age/],
    ['an age of 17', { age: '17' }, /adults: 18/],
    ['an age of 0', { age: '0' }, /adults: 18/],
    ['an age that is no whole number', { age: '2.5' }, /whole number/],
    ['an age over 99', { age: '100' }, /Age: 18 to 99/],
    ['no gender', { gender: '' }, /gender/],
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

  it('accepts 18, and either gender', () => {
    expect(firstProblem({ ...VALID, age: '18' })).toBeNull();
    expect(firstProblem({ ...VALID, gender: 'man' })).toBeNull();
  });

  it('offers only woman and man, the two the contract takes', () => {
    expect(GENDERS).toEqual(['woman', 'man']);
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

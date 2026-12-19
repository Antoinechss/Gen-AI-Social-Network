import { EMPTY_DRAFT } from '../draft';
import { applyVision, clock, levelOf, visionAvailable } from '../vision';

it('is offered only against the mock, never to a build on the real server', () => {
  expect(visionAvailable('prism')).toBe(true);
  expect(visionAvailable('api')).toBe(false);
});

it('fills only what was heard, and marks only what changed', () => {
  const draft = { ...EMPTY_DRAFT, name: 'Mochi', look: 'A cat' };
  const { draft: next, previous, filled } = applyVision(draft, { name: 'Mochi', age: 30 });
  expect(next).toMatchObject({ name: 'Mochi', age: '30', look: 'A cat', unreviewed: ['age'] });
  expect(previous).toEqual({ age: '' });
  expect(filled).toBe(1);
});

it('remembers what was typed across two recordings', () => {
  const first = applyVision({ ...EMPTY_DRAFT, name: 'Biscuit' }, { name: 'Mochi' });
  const second = applyVision(first.draft, { name: 'Momo' });
  expect(first.previous.name).toBe('Biscuit');
  expect(second.previous.name).toBeUndefined();
});

it('leaves out a city the form does not know, and cuts long text to the field', () => {
  const { draft } = applyVision(EMPTY_DRAFT, { city: 'Atlantis', voice: 'a'.repeat(200) });
  expect(draft.city).toBeNull();
  expect(draft.voice).toHaveLength(80);
});

it('writes the clock and the meter', () => {
  expect(clock(7400)).toBe('0:07');
  expect(clock(30_000)).toBe('0:30');
  expect(levelOf(undefined)).toBe(0);
  expect(levelOf(-160)).toBe(0);
  expect(levelOf(-30)).toBe(0.5);
  expect(levelOf(0)).toBe(1);
});

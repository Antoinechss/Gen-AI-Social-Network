import { timeAgo } from '../time';

const NOW = Date.parse('2026-11-27T12:00:00Z');
const ago = (ms: number) => new Date(NOW - ms).toISOString();

describe('timeAgo', () => {
  it.each([
    [ago(20_000), 'now'],
    [ago(5 * 60_000), '5m'],
    [ago(3 * 3_600_000), '3h'],
    [ago(2 * 86_400_000), '2d'],
    [ago(15 * 86_400_000), '2w'],
    ['2025-01-02T00:00:00Z', '2025-01-02'],
    [ago(-60_000), 'now'],
  ])('%s -> %s', (iso, expected) => {
    expect(timeAgo(iso, NOW)).toBe(expected);
  });
});

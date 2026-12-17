import { chooseBefore } from '../deadline';

it('names the day and the time, in the phone’s own time', () => {
  // 20 December 2026 is a Sunday.
  expect(chooseBefore(new Date(2026, 11, 20, 10, 2).toISOString())).toBe(
    'Choose before Sunday, 10:02',
  );
  expect(chooseBefore(new Date(2026, 11, 19, 0, 5).toISOString())).toBe(
    'Choose before Saturday, 00:05',
  );
});

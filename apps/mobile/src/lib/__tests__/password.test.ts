import { isChoosablePassword } from '../password';

it('takes 10 to 256 characters', () => {
  expect(isChoosablePassword('a'.repeat(9))).toBe(false);
  expect(isChoosablePassword('a'.repeat(10))).toBe(true);
  expect(isChoosablePassword('a'.repeat(256))).toBe(true);
  expect(isChoosablePassword('a'.repeat(257))).toBe(false);
});

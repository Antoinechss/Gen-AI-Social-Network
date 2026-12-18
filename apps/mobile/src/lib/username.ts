/**
 * The rule for a username being chosen (sign-up, Apple's username step, Change username;
 * ADR 0062, `ChosenUsername` in the contract): lower-case letters, digits, `.` and `_`, 3 to 30
 * characters, and a `.` or `_` is never first or last and never next to another one.
 *
 * Only a name being chosen is checked. A stored one (`_sam`, `a__b`) is shown as it is, never
 * re-validated. Whether a name is free is the server's to say (`.` and `_` don't count there),
 * never checked on the device.
 */

export const USERNAME_MIN = 3;
export const USERNAME_MAX = 30;

/** The whole rule but the length. */
export const USERNAME_PATTERN = /^[a-z0-9]+([._][a-z0-9]+)*$/;

/** The rule, in one line, under the field. */
export const USERNAME_RULE = 'Letters, numbers, . and _. 3 to 30 characters.';

/** What is typed, made fit as it is typed: lower case, and nothing that can't be in a name. */
export function cleanUsername(text: string): string {
  return text
    .toLowerCase()
    .replace(/[^a-z0-9._]/g, '')
    .slice(0, USERNAME_MAX);
}

/**
 * What is wrong with a name, in words, or `null` when it is a good one. `typing` leaves out
 * what the next key can still fix (a name that ends in `.` or is short is just not finished).
 */
export function usernameProblem(name: string, { typing = false } = {}): string | null {
  if (name === '') return typing ? null : 'Choose a username.';
  if (/^[._]/.test(name)) return 'Can’t start or end with . or _';
  if (/[._]{2}/.test(name)) return 'No two of . or _ in a row';
  if (/[._]$/.test(name)) return typing ? null : 'Can’t start or end with . or _';
  if (name.length < USERNAME_MIN) return typing ? null : 'At least 3 characters.';
  if (name.length > USERNAME_MAX) return 'At most 30 characters.';
  return USERNAME_PATTERN.test(name) ? null : 'Letters, numbers, . and _ only.';
}

export const isChoosableUsername = (name: string): boolean => usernameProblem(name) === null;

/** `409 username_taken`: it can't say which look-alike took the name. */
export const USERNAME_TAKEN = 'That name is taken. Try another.';

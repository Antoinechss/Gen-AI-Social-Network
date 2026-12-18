import {
  cleanUsername,
  isChoosableUsername,
  USERNAME_MAX,
  USERNAME_PATTERN,
  usernameProblem,
} from '../username';

describe('a name being chosen', () => {
  it.each(['sam', 'sam_eats', 'sam.eats', 'a1b', 'jade.vnc', 'a_b.c_d', 'x'.repeat(30), '123'])(
    'accepts %s',
    (name) => {
      expect(isChoosableUsername(name)).toBe(true);
      expect(usernameProblem(name)).toBeNull();
    },
  );

  it.each([
    ['', 'Choose a username.'],
    ['ab', 'At least 3 characters.'],
    ['x'.repeat(31), 'At most 30 characters.'],
    ['_sam', 'Can’t start or end with . or _'],
    ['.sam', 'Can’t start or end with . or _'],
    ['sam_', 'Can’t start or end with . or _'],
    ['sam.', 'Can’t start or end with . or _'],
    ['sam..eats', 'No two of . or _ in a row'],
    ['sam__eats', 'No two of . or _ in a row'],
    ['sam._eats', 'No two of . or _ in a row'],
    ['sam_.eats', 'No two of . or _ in a row'],
    ['Sam', 'Letters, numbers, . and _ only.'],
    ['sam eats', 'Letters, numbers, . and _ only.'],
    ['sam-eats', 'Letters, numbers, . and _ only.'],
    ['séb', 'Letters, numbers, . and _ only.'],
  ])('refuses %j and says what is broken', (name, message) => {
    expect(usernameProblem(name)).toBe(message);
    expect(isChoosableUsername(name)).toBe(false);
  });

  it('is the pattern of the contract, with the length', () => {
    expect(USERNAME_PATTERN.source).toBe('^[a-z0-9]+([._][a-z0-9]+)*$');
  });
});

describe('while typing', () => {
  it('waits for what the next key can fix, and flags what it can’t', () => {
    expect(usernameProblem('', { typing: true })).toBeNull();
    expect(usernameProblem('sa', { typing: true })).toBeNull();
    expect(usernameProblem('sam.', { typing: true })).toBeNull();
    expect(usernameProblem('.', { typing: true })).toBe('Can’t start or end with . or _');
    expect(usernameProblem('sam..', { typing: true })).toBe('No two of . or _ in a row');
  });
});

describe('cleanUsername', () => {
  it('lower-cases, and refuses a space, an accent or anything else as it is typed', () => {
    expect(cleanUsername('Sam Eats!')).toBe('sameats');
    expect(cleanUsername('Séb_É.x')).toBe('sb_.x');
    expect(cleanUsername('sam-eats@home')).toBe('sameatshome');
  });

  it('keeps . and _ (the rule judges where they are)', () => {
    expect(cleanUsername('Sam..Eats')).toBe('sam..eats');
  });

  it('stops at 30 characters, also for a paste', () => {
    expect(cleanUsername('a'.repeat(50))).toHaveLength(USERNAME_MAX);
  });
});

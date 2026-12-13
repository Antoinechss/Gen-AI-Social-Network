import { nextExample, preferHeaders, scriptPicked, scriptRestart } from '../prismScript';

describe('walking through the spawn on the Prism mock', () => {
  it('creates, then shows the looks, then after the pick sets up and finishes', () => {
    scriptRestart();
    expect([nextExample(), nextExample(), nextExample(), nextExample()]).toEqual([
      'creating',
      'creating',
      'looksReady',
      'looksReady',
    ]);
    scriptPicked();
    expect([nextExample(), nextExample(), nextExample()]).toEqual([
      'spawning',
      'spawned',
      'spawned',
    ]);
    scriptRestart();
    expect(nextExample()).toBe('creating');
  });

  it('asks for examples only from the mock, never from services/api', () => {
    scriptRestart();
    expect(preferHeaders('read', 'api')).toBeUndefined();
    expect(preferHeaders('choose', 'api')).toBeUndefined();
    expect(preferHeaders('read', 'prism')).toEqual({ Prefer: 'example=creating' });
    expect(preferHeaders('choose', 'prism')).toEqual({ Prefer: 'example=spawning' });
  });
});

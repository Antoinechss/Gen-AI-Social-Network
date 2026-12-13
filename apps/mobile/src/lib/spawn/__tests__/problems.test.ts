import { ApiError } from '@/api/errors';

import { refusalOf } from '../problems';

const refused = (status: number, code: string, detail?: string) =>
  new ApiError(status, { type: 'x', title: code, status, code, detail });

describe('what a refused spawn call says', () => {
  it('points at the spawn already in progress', () => {
    const refusal = refusalOf(refused(409, 'active_spawn', 'abc'));
    expect(refusal).toMatchObject({ activeSpawnId: 'abc', retryable: false });
  });

  it('says spawning is paused, and that trying again is fine', () => {
    expect(refusalOf(refused(503, 'spawns_paused'))).toMatchObject({
      paused: true,
      retryable: true,
    });
  });

  it('gives the moderator’s fixed sentence for a blocked form', () => {
    const refusal = refusalOf(refused(422, 'spawn_blocked', 'No real people, please.'));
    expect(refusal).toEqual({ message: 'No real people, please.', retryable: false });
  });

  it('says the judge is down without blaming the form', () => {
    expect(refusalOf(refused(503, 'moderation_unavailable'))).toMatchObject({ retryable: true });
  });

  it('keeps the same attempt for a server failure or a lost connection only', () => {
    expect(refusalOf(refused(500, 'server_error')).retryable).toBe(true);
    expect(refusalOf(new TypeError('Network request failed')).retryable).toBe(true);
    expect(refusalOf(refused(422, 'validation_failed')).retryable).toBe(false);
    expect(refusalOf(refused(429, 'rate_limited')).message).toMatch(/tomorrow/);
  });
});

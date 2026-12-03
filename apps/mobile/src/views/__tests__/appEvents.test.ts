import type { AppEvent } from '@/api/types';

import { createAppSessions } from '../appEvents';

describe('app sessions', () => {
  it('pairs an open with its close, and starts a new session each time', () => {
    const events: AppEvent[] = [];
    const sessions = createAppSessions((event) => events.push(event));
    sessions.open();
    sessions.open(); // already open: nothing
    sessions.close();
    sessions.close();
    sessions.open();
    expect(events.map((event) => event.kind)).toEqual(['app_open', 'app_close', 'app_open']);
    expect(events[1]?.session_id).toBe(events[0]?.session_id);
    expect(events[2]?.session_id).not.toBe(events[0]?.session_id);
    expect(new Set(events.map((event) => event.event_id)).size).toBe(3);
  });
});

import { mockFetch, problem, route, type RecordedRequest } from '@/test/utils';

/** A `clip` spawn (ADR 0051) for tests, shaped as the contract's examples are. */
export const SPAWN = '2a4c6e80-1b3d-4f5a-9c7e-8d0f1a3b5c7e';
export const LOOKS = [
  '5d6e7f80-9192-4a3b-8c4d-5e6f708192a3',
  '6e7f8091-a2b3-4c4d-8e5f-607182939495',
  '7f8091a2-b3c4-4d5e-9f60-718293a4b5c6',
];
export const CLIPS = [
  '8091a2b3-c4d5-4e6f-8071-8293a4b5c6d7',
  '91a2b3c4-d5e6-4f70-8182-93a4b5c6d7e8',
  'a2b3c4d5-e6f7-4081-9293-a4b5c6d7e8f9',
];

export const look = (i: number) => ({
  id: LOOKS[i]!,
  image_url: `http://127.0.0.1:4011/look-${i}.jpg`,
});
export const clip = (i: number, keepable = true) => ({
  id: CLIPS[i]!,
  audio_url: `http://127.0.0.1:4011/clip-${i}.mp3`,
  video_url: `http://127.0.0.1:4011/clip-${i}.mp4`,
  duration_s: keepable ? 5.6 : 2.1,
  keepable,
});

const base = {
  id: SPAWN,
  status: 'looks_ready',
  step: null as string | null,
  failure_reason: null as string | null,
  expires_at: '2026-12-15T09:02:00Z' as string | null,
  name: 'Mochi',
  voice_kind: 'clip',
  looks: [] as unknown[],
  voices: [] as unknown[],
  tries_used: 1,
  tries_max: 3,
  new_voices_left: 2,
  chosen_look_id: null as string | null,
  chosen_voice_id: null as string | null,
  ticket: 'held',
  genial: null,
  created_at: '2026-12-12T09:00:00Z',
};

export type ClipSpawn = typeof base;

/** Three looks to pick from: no voice yet. */
export const pickingLook = (over: Partial<ClipSpawn> = {}): ClipSpawn => ({
  ...base,
  looks: [look(0), look(1), look(2)],
  ...over,
});
/** A clip being made from the second look: the server sends no look and no voice. */
export const makingClip = (over: Partial<ClipSpawn> = {}): ClipSpawn => ({
  ...base,
  status: 'creating',
  step: 'making_voices',
  expires_at: null,
  chosen_look_id: LOOKS[1]!,
  ...over,
});
/** Clips to keep or replace, newest last. */
export const clipsReady = (voices: unknown[], over: Partial<ClipSpawn> = {}): ClipSpawn => ({
  ...base,
  looks: [look(1)],
  voices,
  chosen_look_id: LOOKS[1]!,
  ...over,
});

/** A scripted API: what `GET` answers is `server.current`; the tests move it along. */
export function fakeClipApi(start: ClipSpawn = pickingLook()) {
  const server = {
    current: start,
    refuse: null as null | ReturnType<typeof problem>,
  };
  const { requests } = mockFetch((req: RecordedRequest) => {
    switch (route(req)) {
      case 'GET /me':
        return {
          body: {
            id: '3f8a1c2e-6b7d-4e9f-a1b2-c3d4e5f60718',
            username: 'sam_eats',
            created_at: '2026-11-02T09:14:00Z',
            is_spawner: true,
            spawns_left: 1,
          },
        };
      case `GET /spawn/genials/${SPAWN}`:
        return { body: server.current };
      case `PUT /spawn/genials/${SPAWN}/look`:
        if (server.refuse) return server.refuse;
        server.current = makingClip();
        return { status: 202, body: server.current };
      case `POST /spawn/genials/${SPAWN}/voices`:
        if (server.refuse) return server.refuse;
        server.current = makingClip({ new_voices_left: server.current.new_voices_left - 1 });
        return { status: 202, body: server.current };
      case `PUT /spawn/genials/${SPAWN}/choice`: {
        if (server.refuse) return server.refuse;
        const { voice_id } = req.body as { voice_id: string };
        server.current = {
          ...server.current,
          status: 'spawning',
          step: 'setting_up',
          chosen_voice_id: voice_id,
          ticket: 'consumed',
        };
        return { body: server.current };
      }
      default:
        return { status: 404, body: undefined };
    }
  });
  return { server, requests };
}

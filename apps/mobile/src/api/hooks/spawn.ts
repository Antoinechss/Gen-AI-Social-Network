import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';

import { selectKind, useAuthStore } from '@/auth/store';
import { genderOf, type SpawnDraft } from '@/lib/spawn/draft';
import { preferHeaders, scriptPicked, scriptRestart } from '@/lib/spawn/prismScript';

import { api } from '../api';
import { ApiError, unwrap } from '../errors';
import { queryKeys } from '../queryKeys';
import type { CreateSpawnRequest, Spawn } from '../types';

/** How often a spawn is read while something is being made. */
export const POLL_MS = 3000;
/** Candidate files are links that work for 10 minutes: read again well before that. */
export const REFRESH_LINKS_MS = 8 * 60 * 1000;

export const isRunning = (spawn: Spawn) =>
  spawn.status === 'creating' || spawn.status === 'spawning';

/** What the form collected, as `POST /spawn/genials` wants it. */
export function toRequest(draft: SpawnDraft): CreateSpawnRequest {
  return {
    show_credit: draft.showCredit,
    name: draft.name.trim(),
    age: Number(draft.age.trim()),
    gender: genderOf(draft),
    look: draft.look.trim(),
    personality: draft.personality.trim(),
    voice: draft.voice.trim(),
    story: draft.story.trim(),
    home_city: draft.city ?? '',
    confirmed_original: true,
  };
}

/**
 * `GET /spawn/genials/{id}`: where a spawn stands. Read every few seconds while it is being
 * made, and again before its file links expire while the person is choosing.
 */
export function useSpawn(spawnId: string | null) {
  const isUser = useAuthStore(selectKind) === 'user';
  return useQuery({
    queryKey: queryKeys.spawn(spawnId ?? ''),
    queryFn: () =>
      unwrap(
        api.GET('/spawn/genials/{spawn_id}', {
          params: { path: { spawn_id: spawnId ?? '' } },
          headers: preferHeaders('read'),
        }),
      ),
    enabled: isUser && spawnId !== null,
    refetchInterval: (query) => {
      const spawn = query.state.data;
      if (!spawn) return false;
      if (isRunning(spawn)) return POLL_MS;
      return spawn.status === 'looks_ready' ? REFRESH_LINKS_MS : false;
    },
    // A failed read of a spawn that exists is worth another try; a 404 is not.
    retry: (count, error) => count < 2 && !(error instanceof ApiError && error.status === 404),
  });
}

/** `POST /spawn/genials`. `key` is one `Idempotency-Key` per attempt, reused on a retry. */
export function useCreateSpawn() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ draft, key }: { draft: SpawnDraft; key: string }) => {
      scriptRestart();
      return unwrap(
        api.POST('/spawn/genials', { body: toRequest(draft), headers: { 'Idempotency-Key': key } }),
      );
    },
    onSuccess: (spawn) => queryClient.setQueryData(queryKeys.spawn(spawn.id), spawn),
  });
}

/** `POST /spawn/genials/{id}/looks`: three new looks (the voices stay). */
export function useRetryLooks(spawnId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: () => {
      scriptRestart();
      return unwrap(
        api.POST('/spawn/genials/{spawn_id}/looks', {
          params: { path: { spawn_id: spawnId } },
        }),
      );
    },
    onSuccess: (spawn) => queryClient.setQueryData(queryKeys.spawn(spawnId), spawn),
  });
}

/** `PUT /spawn/genials/{id}/choice`: keep this look and this voice (the voice is approved). */
export function useChooseSpawn(spawnId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (pick: { look_id: string; voice_id: string }) => {
      scriptPicked();
      return unwrap(
        api.PUT('/spawn/genials/{spawn_id}/choice', {
          params: { path: { spawn_id: spawnId } },
          body: pick,
          headers: preferHeaders('choose'),
        }),
      );
    },
    onSuccess: (spawn) => queryClient.setQueryData(queryKeys.spawn(spawnId), spawn),
  });
}

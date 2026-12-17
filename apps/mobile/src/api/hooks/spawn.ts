import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';

import { selectKind, useAuthStore } from '@/auth/store';
import type { SpawnDraft } from '@/lib/spawn/draft';
import { preferHeaders, scriptPicked, scriptRestart } from '@/lib/spawn/prismScript';

import { api } from '../api';
import { ApiError, RequestTimeout, unwrap } from '../errors';
import { SPAWN_TIMEOUT_MS, withTimeout } from '../timeout';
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
  // The form can't be sent without one (`firstProblem`).
  if (draft.gender === '') throw new Error('The form has no gender');
  return {
    show_credit: draft.showCredit,
    name: draft.name.trim(),
    age: Number(draft.age.trim()),
    gender: draft.gender,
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
      withTimeout(SPAWN_TIMEOUT_MS, (signal) =>
        unwrap(
          api.GET('/spawn/genials/{spawn_id}', {
            params: { path: { spawn_id: spawnId ?? '' } },
            headers: preferHeaders('read'),
            signal,
          }),
        ),
      ),
    enabled: isUser && spawnId !== null,
    refetchInterval: (query) => {
      const spawn = query.state.data;
      if (!spawn) return false;
      if (isRunning(spawn)) return POLL_MS;
      return spawn.status === 'looks_ready' ? REFRESH_LINKS_MS : false;
    },
    // A failed read of a spawn that exists is worth another try; a 404 is not, and a read that
    // already waited 20 seconds says so now (the screen offers Retry) instead of waiting more.
    retry: (count, error) =>
      count < 2 &&
      !(error instanceof ApiError && error.status === 404) &&
      !(error instanceof RequestTimeout),
  });
}

/** `POST /spawn/genials`. `key` is one `Idempotency-Key` per attempt, reused on a retry. */
export function useCreateSpawn() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ draft, key }: { draft: SpawnDraft; key: string }) => {
      scriptRestart();
      return withTimeout(SPAWN_TIMEOUT_MS, (signal) =>
        unwrap(
          api.POST('/spawn/genials', {
            body: toRequest(draft),
            headers: { 'Idempotency-Key': key },
            signal,
          }),
        ),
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
      return withTimeout(SPAWN_TIMEOUT_MS, (signal) =>
        unwrap(
          api.POST('/spawn/genials/{spawn_id}/looks', {
            params: { path: { spawn_id: spawnId } },
            signal,
          }),
        ),
      );
    },
    onSuccess: (spawn) => queryClient.setQueryData(queryKeys.spawn(spawnId), spawn),
  });
}

/** `POST /spawn/genials/{id}/voices`: three new voices (the looks stay). */
export function useRetryVoices(spawnId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: () => {
      scriptRestart();
      return withTimeout(SPAWN_TIMEOUT_MS, (signal) =>
        unwrap(
          api.POST('/spawn/genials/{spawn_id}/voices', {
            params: { path: { spawn_id: spawnId } },
            signal,
          }),
        ),
      );
    },
    onSuccess: (spawn) => queryClient.setQueryData(queryKeys.spawn(spawnId), spawn),
  });
}

/**
 * `PUT /spawn/genials/{id}/look`: a `clip` spawn's look is picked, and its first clip is made
 * from it (ADR 0051). The pick is final.
 */
export function useChooseLook(spawnId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (lookId: string) => {
      scriptRestart();
      return withTimeout(SPAWN_TIMEOUT_MS, (signal) =>
        unwrap(
          api.PUT('/spawn/genials/{spawn_id}/look', {
            params: { path: { spawn_id: spawnId } },
            body: { look_id: lookId },
            signal,
          }),
        ),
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
      return withTimeout(SPAWN_TIMEOUT_MS, (signal) =>
        unwrap(
          api.PUT('/spawn/genials/{spawn_id}/choice', {
            params: { path: { spawn_id: spawnId } },
            body: pick,
            headers: preferHeaders('choose'),
            signal,
          }),
        ),
      );
    },
    onSuccess: (spawn) => queryClient.setQueryData(queryKeys.spawn(spawnId), spawn),
  });
}

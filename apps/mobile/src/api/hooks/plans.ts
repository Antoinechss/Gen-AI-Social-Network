import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useIsFocused } from 'expo-router';

import { selectKind, useAuthStore } from '@/auth/store';

import { api } from '../api';
import { unwrap } from '../errors';
import { queryKeys } from '../queryKeys';
import { SPAWN_TIMEOUT_MS, withTimeout } from '../timeout';
import type { NudgeList, PlanName, SparksPackKey } from '../types';

/** `GET /me/sparks`: the Sparks you hold. Signed-in users only. */
export function useSparks() {
  const isUser = useAuthStore(selectKind) === 'user';
  return useQuery({
    queryKey: queryKeys.sparks,
    queryFn: () =>
      withTimeout(SPAWN_TIMEOUT_MS, (signal) => unwrap(api.GET('/me/sparks', { signal }))),
    enabled: isUser,
  });
}

/** `POST /me/sparks/purchases`: simulated, nothing is charged. `key` is one per attempt. */
export function useBuyPack() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ pack, key }: { pack: SparksPackKey; key: string }) =>
      withTimeout(SPAWN_TIMEOUT_MS, (signal) =>
        unwrap(
          api.POST('/me/sparks/purchases', {
            body: { pack },
            headers: { 'Idempotency-Key': key },
            signal,
          }),
        ),
      ),
    onSuccess: (sparks) => queryClient.setQueryData(queryKeys.sparks, sparks),
  });
}

/** `PUT /me/genials/{handle}/plan`: start a plan (simulated). */
export function useSetPlan(handle: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (plan: PlanName) =>
      withTimeout(SPAWN_TIMEOUT_MS, (signal) =>
        unwrap(
          api.PUT('/me/genials/{handle}/plan', {
            params: { path: { handle } },
            body: { plan },
            signal,
          }),
        ),
      ),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: queryKeys.myGenials }),
  });
}

/** `POST /me/genials/{handle}/extra-posts`: an extra photo or video, paid in Sparks. */
export function useOrderExtra(handle: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ kind, key }: { kind: 'photo' | 'video'; key: string }) =>
      withTimeout(SPAWN_TIMEOUT_MS, (signal) =>
        unwrap(
          api.POST('/me/genials/{handle}/extra-posts', {
            params: { path: { handle } },
            body: { kind },
            headers: { 'Idempotency-Key': key },
            signal,
          }),
        ),
      ),
    onSuccess: ({ balance }) => {
      queryClient.setQueryData(queryKeys.sparks, { balance });
      return queryClient.invalidateQueries({ queryKey: queryKeys.myGenials });
    },
  });
}

/** `POST /me/genials/{handle}/nudges`: a push for the genial, paid in Sparks. */
export function useNudge(handle: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ text, key }: { text: string; key: string }) =>
      withTimeout(SPAWN_TIMEOUT_MS, (signal) =>
        unwrap(
          api.POST('/me/genials/{handle}/nudges', {
            params: { path: { handle } },
            body: { text },
            headers: { 'Idempotency-Key': key },
            signal,
          }),
        ),
      ),
    onSuccess: ({ nudge, ...sparks }) => {
      queryClient.setQueryData(queryKeys.sparks, sparks);
      // A server older than 0.30.0 sends no nudge: nothing to follow.
      if (!nudge) return;
      queryClient.setQueryData<NudgeList>(queryKeys.nudges(handle), (list) => ({
        items: [nudge, ...(list?.items ?? []).filter((other) => other.id !== nudge.id)],
      }));
    },
  });
}

/** How often a screen that follows a nudge asks again. */
export const NUDGE_REFRESH_MS = 30 * 1000;

/**
 * `GET /me/genials/{handle}/nudges`: your last nudges to it, newest first. Read when the
 * screen comes into view and, with `follow`, every 30 seconds while it stays there, until that
 * nudge can't change any more. A server older than 0.30.0 answers 404: there is just no data.
 */
export function useNudges(handle: string, { follow }: { follow?: string } = {}) {
  const isUser = useAuthStore(selectKind) === 'user';
  const focused = useIsFocused();
  return useQuery({
    queryKey: queryKeys.nudges(handle),
    queryFn: () =>
      withTimeout(SPAWN_TIMEOUT_MS, (signal) =>
        unwrap(api.GET('/me/genials/{handle}/nudges', { params: { path: { handle } }, signal })),
      ),
    enabled: isUser && handle !== '',
    subscribed: focused,
    refetchOnMount: 'always',
    refetchInterval: ({ state }) => {
      if (!follow || state.error) return false;
      const now = state.data?.items.find((nudge) => nudge.id === follow)?.state;
      return now === 'posted' || now === 'dropped' ? false : NUDGE_REFRESH_MS;
    },
  });
}
